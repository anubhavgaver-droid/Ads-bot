"""Force Subscribe.

Users must join up to FSUB_MAX (10) channels before they get files.
Two modes per channel:
  normal  -> user must be a member of the channel
  request -> channel is private with "request to join": the user only has to SEND a
             join request. The bot records every request (chat_join_request update)
             and checks it - approval is not needed.

Flow on a file link:  force-sub check -> ad verification -> delivery
Admin UI:  /admin -> 📢 Force Sub
"""
import asyncio
import html
import logging
import re
import time

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, ChatJoinRequest, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message)

import config
from db import db
from links import not_cmd
from ui import PER_PAGE, admin_filter, pager
from verify import proceed

log = logging.getLogger("fsub")

fsub_router = Router()  # public: join-request tracking + "I have joined" button
fsub_admin_router = Router()  # admin only: management UI
fsub_admin_router.message.filter(admin_filter)
fsub_admin_router.callback_query.filter(admin_filter)


def b(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)


# ======================= core: checking =======================
async def channels():
    return await db.fsub.find().sort("added", 1).to_list(config.FSUB_MAX)


async def is_joined(bot: Bot, ch: dict, uid: int) -> bool:
    cid = ch["_id"]
    try:
        m = await bot.get_chat_member(cid, uid)
        if m.status in ("member", "administrator", "creator"):
            return True
        if m.status == "restricted" and getattr(m, "is_member", False):
            return True
    except Exception as e:
        # bot lost access / channel deleted -> don't lock every user out
        log.warning("fsub check failed for %s: %s", cid, e)
        return True
    if ch["mode"] == "request":
        return await db.fsub_req.count_documents({"_id": f"{cid}:{uid}"}, limit=1) > 0
    return False


async def missing_channels(bot: Bot, uid: int) -> list:
    """Channels the user still has to join (checked in parallel = fast)."""
    chs = await channels()
    if not chs:
        return []
    res = await asyncio.gather(*(is_joined(bot, c, uid) for c in chs))
    return [c for c, ok in zip(chs, res) if not ok]


# ======================= core: prompt shown to users =======================
def prompt_kb(missing: list, payload: str) -> InlineKeyboardMarkup:
    rows = []
    for c in missing:
        icon = "📩 Request" if c["mode"] == "request" else "➕ Join"
        rows.append([InlineKeyboardButton(text=f"{icon} · {c['title'][:30]}", url=c["link"])])
    rows.append([b("✅ I have joined — Click", f"fj:{payload}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def prompt_text(missing: list) -> str:
    t = ("🔔 <b>Join required</b>\n\nTo get your files, join the channel(s) below "
         "and then press <b>✅ I have joined</b>.")
    if any(c["mode"] == "request" for c in missing):
        t += "\n\n📩 For <b>Request</b> channels just send the join request — approval is not needed."
    return t


async def send_prompt(bot: Bot, uid: int, missing: list, payload: str):
    await bot.send_message(uid, prompt_text(missing), reply_markup=prompt_kb(missing, payload))


@fsub_router.chat_join_request()
async def on_join_request(req: ChatJoinRequest):
    """Remember who sent a join request to one of our force-sub channels."""
    if await db.fsub.count_documents({"_id": req.chat.id}, limit=1):
        await db.fsub_req.update_one(
            {"_id": f"{req.chat.id}:{req.from_user.id}"},
            {"$set": {"chat": req.chat.id, "user": req.from_user.id, "at": int(time.time())}},
            upsert=True)


@fsub_router.callback_query(F.data.startswith("fj:"))
async def joined(c: CallbackQuery, bot: Bot):
    payload = c.data[3:]
    missing = await missing_channels(bot, c.from_user.id)
    if missing:
        await c.answer("❌ You haven't joined all channels yet!", show_alert=True)
        try:
            await c.message.edit_text(prompt_text(missing), reply_markup=prompt_kb(missing, payload))
        except Exception:
            pass  # nothing changed
        return
    await c.answer("✅ Verified!")
    try:
        await c.message.delete()
    except Exception:
        pass
    await proceed(bot, c.from_user.id, payload)


# ======================= admin UI =======================
class AddChan(StatesGroup):
    wait = State()
    mode = State()


async def make_link(bot: Bot, chat, mode: str) -> str:
    if mode == "request":
        l = await bot.create_chat_invite_link(chat.id, name="FSub request", creates_join_request=True)
        return l.invite_link
    if chat.username:
        return f"https://t.me/{chat.username}"
    l = await bot.create_chat_invite_link(chat.id, name="FSub")
    return l.invite_link


async def refresh_count():
    db.fsub_n = await db.fsub.count_documents({})


async def menu_view(page: int = 0):
    """Full list in the text + 5 channels per page in the buttons (Back / Next)."""
    chs = await channels()
    if chs:
        lines = "\n".join(
            f"{i}. {'📩' if c['mode'] == 'request' else '✅'} {html.escape(c['title'])} "
            f"· <i>{'Request' if c['mode'] == 'request' else 'Normal'}</i>"
            for i, c in enumerate(chs, 1))
    else:
        lines = "No channels added yet."
    text = (f"📢 <b>Force Subscribe</b> · {len(chs)}/{config.FSUB_MAX}\n\n{lines}\n\n"
            "Tap 🔁 to switch <b>Normal ⇄ Request</b>, 🗑 to remove.")
    page, nav = pager("fs:pg", page, len(chs))
    rows = []
    for c in chs[page * PER_PAGE:(page + 1) * PER_PAGE]:
        mode = "Request" if c["mode"] == "request" else "Normal"
        rows.append([b(f"🔁 {c['title'][:20]} · {mode}", f"fs:m:{c['_id']}:{page}"),
                     b("🗑", f"fs:d:{c['_id']}:{page}")])
    if nav:
        rows.append(nav)
    rows.append([b("➕ Add Channel", "fs:add")])
    rows.append([b("⬅️ Back", "p3:home")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


async def _show_menu(c: CallbackQuery, page: int = 0):
    text, kb = await menu_view(page)
    try:
        await c.message.edit_text(text, reply_markup=kb)
    except Exception:
        pass


@fsub_admin_router.callback_query(F.data == "fs:menu")
async def menu(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await _show_menu(c, 0)
    await c.answer()


@fsub_admin_router.callback_query(F.data.startswith("fs:pg:"))
async def menu_page(c: CallbackQuery):
    await _show_menu(c, int(c.data.split(":")[2]))
    await c.answer()


@fsub_admin_router.callback_query(F.data.startswith("fs:d:"))
async def delete(c: CallbackQuery):
    parts = c.data.split(":")
    cid, page = int(parts[2]), int(parts[3]) if len(parts) > 3 else 0
    await db.fsub.delete_one({"_id": cid})
    await db.fsub_req.delete_many({"chat": cid})
    await refresh_count()
    await _show_menu(c, page)
    await c.answer("Removed ✅")


@fsub_admin_router.callback_query(F.data.startswith("fs:m:"))
async def toggle_mode(c: CallbackQuery, bot: Bot):
    parts = c.data.split(":")
    cid, page = int(parts[2]), int(parts[3]) if len(parts) > 3 else 0
    ch = await db.fsub.find_one({"_id": cid})
    if not ch:
        await c.answer("Not found.")
        return
    new = "normal" if ch["mode"] == "request" else "request"
    try:
        chat = await bot.get_chat(cid)
        link = await make_link(bot, chat, new)
    except Exception:
        await c.answer("❌ Couldn't create the invite link. Give the bot the 'Invite Users via Link' "
                       "admin right in that channel.", show_alert=True)
        return
    await db.fsub.update_one({"_id": cid}, {"$set": {"mode": new, "link": link}})
    await _show_menu(c, page)
    await c.answer(f"Mode: {new.title()}")


@fsub_admin_router.callback_query(F.data == "fs:add")
async def add_start(c: CallbackQuery, state: FSMContext):
    if await db.fsub.count_documents({}) >= config.FSUB_MAX:
        await c.answer(f"Maximum {config.FSUB_MAX} channels allowed.", show_alert=True)
        return
    await state.set_state(AddChan.wait)
    await c.message.edit_text(
        "➕ <b>Add channel</b>\n\nAdd the bot as <b>admin</b> in the channel "
        "(with <b>Invite Users via Link</b> right), then <b>forward any message</b> from that channel here "
        "or send its ID like <code>-100123…</code>.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[b("❌ Cancel", "fs:menu")]]))
    await c.answer()


@fsub_admin_router.message(AddChan.wait, not_cmd)
async def add_got(m: Message, state: FSMContext, bot: Bot):
    cid = None
    o = m.forward_origin
    if o is not None and getattr(o, "type", None) == "channel":
        cid = o.chat.id
    elif m.text and re.fullmatch(r"-?\d+", m.text.strip()):
        cid = int(m.text.strip())
    if cid is None:
        await m.answer("❌ Forward a message from the channel, or send its ID.")
        return
    if await db.fsub.count_documents({"_id": cid}, limit=1):
        await m.answer("⚠️ This channel is already added.")
        return
    if await db.fsub.count_documents({}) >= config.FSUB_MAX:
        await state.clear()
        await m.answer(f"❌ Maximum {config.FSUB_MAX} channels allowed.")
        return
    try:
        me = await bot.get_chat_member(cid, bot.id)
        if me.status not in ("administrator", "creator"):
            raise ValueError("not admin")
        chat = await bot.get_chat(cid)
    except Exception:
        await m.answer("❌ Bot is not admin in that channel (or the ID is wrong). "
                       "Add the bot as admin and try again.")
        return
    title = chat.title or str(cid)
    await state.update_data(cid=cid, title=title)
    await state.set_state(AddChan.mode)
    await m.answer(
        f"📢 <b>{html.escape(title)}</b>\n\nChoose the mode:\n"
        "• <b>Normal</b> — user must join the channel\n"
        "• <b>Request</b> — user must send a join request (private channel with request-to-join)",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [b("✅ Normal (join)", "fs:new:normal"), b("📩 Request", "fs:new:request")],
            [b("❌ Cancel", "fs:menu")]]))


@fsub_admin_router.callback_query(F.data.startswith("fs:new:"), AddChan.mode)
async def add_mode(c: CallbackQuery, state: FSMContext, bot: Bot):
    mode = c.data.split(":")[2]
    d = await state.get_data()
    if mode not in ("normal", "request") or "cid" not in d:
        await c.answer("Expired, start again.")
        return
    if await db.fsub.count_documents({}) >= config.FSUB_MAX:
        await c.answer(f"Maximum {config.FSUB_MAX} channels allowed.", show_alert=True)
        return
    try:
        chat = await bot.get_chat(d["cid"])
        link = await make_link(bot, chat, mode)
    except Exception:
        await c.answer("❌ Couldn't create the invite link. Give the bot the 'Invite Users via Link' "
                       "admin right in that channel.", show_alert=True)
        return
    await db.fsub.update_one(
        {"_id": d["cid"]},
        {"$set": {"title": d["title"], "mode": mode, "link": link, "added": int(time.time())}},
        upsert=True)
    await refresh_count()
    await state.clear()
    await _show_menu(c, 0)
    await c.answer("✅ Added")
