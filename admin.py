"""⚙️ Settings engine (owners + admins). The panel itself is built in pages.py.

Shared "settings engine" used by every page:
  t:<key>:<page>              toggle ON/OFF   (✅ / ❌)
  tm:<key>:<page>             timer menu with quick-pick buttons (+ ✏️ Custom)
  tv:<key>:<page>:<value>     quick-pick chosen
  s:<key>:<page>              type a text / number
  c:<key>:<page>              pick a channel (forward a post or send ID)
  k:<key>:<page>              send a sticker
Also: admins (paged), stats, broadcast, ban, restart and the log-channel helpers.
"""
import asyncio
import html
import logging
import os
import re
import sys
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from db import STATE, db, spawn
from links import not_cmd
from meta import CHANNELS, HINTS, LABELS, NO_CUSTOM, NUMERIC, RANGES, TIMERS, fmt_value
from pages import render_page
from shortener import describe, parse_shortener
from svcycle import local_time_str
from ui import (PER_PAGE, Form, admin_filter, b, clear_admin_commands, pager,
                set_admin_commands)

log = logging.getLogger("admin")

admin_router = Router()
admin_router.message.filter(admin_filter)
admin_router.callback_query.filter(admin_filter)


# ======================= log channel =======================
async def send_log(bot: Bot, text: str):
    ch = db.geti("log_channel")
    if not ch:
        return
    try:
        await bot.send_message(ch, text, disable_web_page_preview=True)
    except Exception as e:
        log.warning("log channel: %s", e)


async def log_new_user(bot: Bot, u):
    total = await db.users.count_documents({})
    name = html.escape(u.full_name or "User")
    await send_log(
        bot,
        f"#new_user 👤\n\n"
        f"<b>Name:</b> <a href=\"tg://user?id={u.id}\">{name}</a>\n"
        f"<b>ID:</b> <code>{u.id}</code>\n"
        f"<b>Username:</b> {('@' + u.username) if u.username else '—'}\n"
        f"<b>Language:</b> {u.language_code or '—'}\n"
        f"<b>Premium:</b> {'yes' if getattr(u, 'is_premium', False) else 'no'}\n"
        f"<b>Total users:</b> {total}")


async def announce_start(bot: Bot):
    """Runs on every start / deploy / restart."""
    await send_log(
        bot,
        f"#restart ♻️ <b>Bot started / deployed</b>\n"
        f"v{config.VERSION} · @{STATE['bot']}\n"
        f"🕒 {local_time_str()}")
    rb = db.geti("restart_by")
    if rb:
        await db.set("restart_by", "")
        try:
            await bot.send_message(rb, "✅ Bot restarted successfully.")
        except Exception:
            pass


# ======================= helpers =======================
class AdminForm(StatesGroup):
    add = State()


def view_for(page: str):
    return render_page(page)


async def show(c: CallbackQuery, text: str, kb):
    try:
        await c.message.edit_text(text, reply_markup=kb)
    except Exception:
        pass  # "message is not modified"


def cancel_kb(page: str, target: str = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[b("❌ Cancel", target or f"{page}:home")]])


def display_value(k: str) -> str:
    v = db.get(k)
    return describe(v) if k in ("sh1", "sh2") and v else v  # never show API keys


def prompt_for(k: str) -> str:
    if k in TIMERS:
        _, label, unit, _, lo, hi = TIMERS[k]
        return f"✏️ Send <b>{label}</b> as a number of <b>{unit}s</b> ({lo}–{hi})"
    return f"✏️ Send new value for <b>{LABELS[k]}</b>"


# ======================= pages / navigation =======================
@admin_router.message(Command("admin", "settings"))
async def settings_cmd(m: Message, state: FSMContext):
    await state.clear()
    text, kb = render_page("p1")
    await m.answer(text, reply_markup=kb)


@admin_router.callback_query(F.data == "a:home")
async def settings_home(c: CallbackQuery, state: FSMContext):
    await state.clear()
    text, kb = render_page("p1")
    await show(c, text, kb)
    await c.answer()


@admin_router.callback_query(F.data.regexp(r"^p[1-4]:home$"))
async def open_page(c: CallbackQuery, state: FSMContext):
    await state.clear()
    text, kb = render_page(c.data.split(":")[0])
    await show(c, text, kb)
    await c.answer()


@admin_router.callback_query(F.data == "noop")
async def noop(c: CallbackQuery):
    await c.answer()


# ======================= settings engine =======================
@admin_router.callback_query(F.data.startswith("t:"))
async def toggle(c: CallbackQuery):
    _, k, p = c.data.split(":")
    await db.set(k, "0" if db.get(k) == "1" else "1")
    text, kb = view_for(p)
    await show(c, text, kb)
    await c.answer("Updated ✅")


@admin_router.callback_query(F.data.startswith("tm:"))
async def timer_menu(c: CallbackQuery):
    _, k, p = c.data.split(":")
    icon, label, unit, presets, lo, hi = TIMERS[k]
    cur = db.geti(k)
    rows, row = [], []
    for v in presets:
        row.append(b(("✅ " if v == cur else "") + fmt_value(unit, v), f"tv:{k}:{p}:{v}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if k not in NO_CUSTOM:
        rows.append([b("✏️ Custom", f"s:{k}:{p}")])
    rows.append([b("⬅️ Back", f"{p}:home")])
    await show(c, f"{icon} <b>{label}</b>\n\nCurrent: <b>{fmt_value(unit, cur)}</b>\nChoose 👇",
               InlineKeyboardMarkup(inline_keyboard=rows))
    await c.answer()


@admin_router.callback_query(F.data.startswith("tv:"))
async def timer_pick(c: CallbackQuery):
    _, k, p, v = c.data.split(":")
    if k not in TIMERS or int(v) not in TIMERS[k][3]:
        await c.answer("Invalid.")
        return
    await db.set(k, int(v))
    text, kb = view_for(p)
    await show(c, text, kb)
    await c.answer("Saved ✅")


@admin_router.callback_query(F.data.startswith("s:"))
async def ask_setting(c: CallbackQuery, state: FSMContext):
    _, k, p = c.data.split(":")
    await state.set_state(Form.value)
    await state.update_data(kind="set", key=k, back=p)
    cur = html.escape(display_value(k)) or "—"
    await show(c, f"{prompt_for(k)}\n\nCurrent:\n<code>{cur}</code>" + HINTS.get(k, ""), cancel_kb(p))
    await c.answer()


@admin_router.callback_query(F.data.startswith("c:"))
async def ask_channel(c: CallbackQuery, state: FSMContext):
    _, k, p = c.data.split(":")
    await state.set_state(Form.value)
    await state.update_data(kind="chan", key=k, back=p)
    await show(
        c,
        f"{CHANNELS[k]}\n\nCurrent: <code>{db.get(k) or 'not set'}</code>\n\n"
        "Add the bot as <b>admin</b> in the channel, then <b>forward any message</b> from that channel here "
        "(or send its ID like <code>-100123…</code>).\nSend <code>-</code> to remove.",
        cancel_kb(p))
    await c.answer()


@admin_router.callback_query(F.data.startswith("k:"))
async def ask_sticker(c: CallbackQuery, state: FSMContext):
    _, k, p = c.data.split(":")
    await state.set_state(Form.value)
    await state.update_data(kind="sticker", key=k, back=p)
    cur = "✅ set" if db.get("start_sticker") else "not set"
    await show(
        c,
        f"🎞 <b>Start Sticker</b> · {cur}\n\nSend a sticker (animated, video or loading sticker). It plays for "
        f"<b>{db.geti('sticker_secs', 2)}s</b> when someone presses /start (also via deep links), "
        "then it is deleted and the home page appears.\n\nSend <code>-</code> to remove.",
        cancel_kb(p))
    await c.answer()


@admin_router.message(Form.value, not_cmd)
async def got_value(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    kind, back = d.get("kind"), d.get("back", "p1")
    await state.clear()

    if kind == "set":
        k, v = d["key"], (m.text or "").strip()
        if k in NUMERIC:
            lo, hi = RANGES.get(k, (0, 10 ** 9))
            if not (v.isdigit() and lo <= int(v) <= hi):
                text, kb = view_for(back)
                msg = f"❌ Send a number between {lo} and {hi}." if k in RANGES else "❌ Numbers only."
                await m.answer(msg + "\n\n" + text, reply_markup=kb)
                return
        err = None
        if k in ("sh1", "sh2"):
            if v == "-":
                v = ""
            elif not parse_shortener(v):
                err = ("❌ Format: <code>domain API_KEY</code> (e.g. <code>gplinks.in abc123</code>) "
                       "or a full API URL containing {url}.")
        elif k in ("tut_monetag", "tut_shortener"):
            if v == "-":
                v = ""
            elif not v.startswith(("http://", "https://")):
                err = "❌ Send a link starting with http:// or https:// (or - to remove)."
        elif k == "verify_tag" and v == "-":
            v = ""
        if err:
            text, kb = view_for(back)
            await m.answer(err + "\n\n" + text, reply_markup=kb)
            return
        await db.set(k, v)
        if k in ("sh1", "sh2"):
            try:
                await m.delete()  # don't leave the API key lying in the chat
            except Exception:
                pass
        note = "✅ Saved."
        if d.get("activate") and v:  # first-time setup from "➕ Add Verification"
            await db.set("verify_mode", d["activate"])
            note = "✅ Saved & verification activated."
        text, kb = view_for(back)
        await m.answer(note + "\n\n" + text, reply_markup=kb)

    elif kind == "chan":
        k, v = d["key"], (m.text or "").strip()
        if v == "-":
            await db.set(k, "")
            text, kb = view_for(back)
            await m.answer(f"✅ {CHANNELS[k]} removed.\n\n" + text, reply_markup=kb)
            return
        cid = None
        o = m.forward_origin
        if o is not None and getattr(o, "type", None) == "channel":
            cid = o.chat.id
        elif re.fullmatch(r"-?\d+", v):
            cid = int(v)
        text, kb = view_for(back)
        if cid is None:
            await m.answer("❌ Forward a message from the channel, or send its ID.\n\n" + text, reply_markup=kb)
            return
        try:
            me = await bot.get_chat_member(cid, bot.id)
            if me.status not in ("administrator", "creator"):
                raise ValueError("not admin")
            chat = await bot.get_chat(cid)
        except Exception:
            await m.answer("❌ Bot is not admin in that channel (or the ID is wrong). "
                           "Add the bot as admin and try again.\n\n" + text, reply_markup=kb)
            return
        await db.set(k, cid)
        if k == "log_channel":
            await send_log(bot, "✅ #log_channel connected")
        text, kb = view_for(back)
        await m.answer(f"✅ {CHANNELS[k]} set: <b>{html.escape(chat.title or str(cid))}</b>\n\n" + text,
                       reply_markup=kb)

    elif kind == "sticker":
        if m.sticker:
            await db.set("start_sticker", m.sticker.file_id)
            note = "✅ Start sticker saved."
        elif (m.text or "").strip() == "-":
            await db.set("start_sticker", "")
            note = "✅ Start sticker removed."
        else:
            note = "❌ Please send a sticker (or - to remove)."
        text, kb = view_for(back)
        await m.answer(note + "\n\n" + text, reply_markup=kb)

    elif kind == "ban":
        t = (m.text or "").strip()
        u = await db.users.find_one({"_id": int(t)}) if t.isdigit() else None
        text, kb = view_for("p4")
        if not u:
            await m.answer("❌ User not found.\n\n" + text, reply_markup=kb)
            return
        new = 0 if u.get("banned") else 1
        await db.users.update_one({"_id": u["_id"]}, {"$set": {"banned": new}})
        st = "BANNED 🚫" if new else "UNBANNED ✅"
        await m.answer(f"User <code>{t}</code> is now {st}\n\n" + text, reply_markup=kb)

    elif kind == "bc":
        ids = await db.all_ids()
        note = await m.answer(f"📢 Sending to {len(ids)} users…")
        ok = fail = 0
        for uid in ids:
            try:
                await m.copy_to(uid)
                ok += 1
            except Exception:
                fail += 1
            await asyncio.sleep(0.05)
        text, kb = view_for("p4")
        await note.edit_text(f"✅ Broadcast done · Sent: {ok} · Failed: {fail}\n\n" + text, reply_markup=kb)


# ======================= stats / broadcast / ban (page 4) =======================
@admin_router.callback_query(F.data == "a:stats")
async def stats(c: CallbackQuery):
    s = await db.stats()
    t = (f"📊 <b>Stats</b>\n\n"
         f"👥 Users: <b>{s['users']}</b> (+{s['new24']} in 24h)\n"
         f"🔗 Links: <b>{s['links']}</b> · 📢 Force-sub: <b>{s['fsub']}</b>\n"
         f"📺 Ads watched: <b>{s['ads']}</b> · 🪙 Coins: <b>{s['coins']}</b>\n"
         f"🚫 Banned: <b>{s['banned']}</b> · 👥 Admins: <b>{len(db.admin_ids)}</b>")
    await show(c, t, InlineKeyboardMarkup(inline_keyboard=[[b("🔄 Refresh", "a:stats"), b("⬅️ Back", "p4:home")]]))
    await c.answer()


@admin_router.callback_query(F.data == "a:bc")
async def ask_bc(c: CallbackQuery, state: FSMContext):
    await state.set_state(Form.value)
    await state.update_data(kind="bc", back="p4")
    await show(c, "📢 Send the message to broadcast (text / photo / anything).", cancel_kb("p4"))
    await c.answer()


@admin_router.callback_query(F.data == "a:ban")
async def ask_ban(c: CallbackQuery, state: FSMContext):
    await state.set_state(Form.value)
    await state.update_data(kind="ban", back="p4")
    await show(c, "🚫 Send the user ID to ban / unban (toggle).", cancel_kb("p4"))
    await c.answer()


# ======================= restart =======================
@admin_router.callback_query(F.data == "a:restart")
async def restart_ask(c: CallbackQuery):
    await show(c, "🔄 Restart the bot now?", InlineKeyboardMarkup(inline_keyboard=[
        [b("✅ Yes, restart", "a:restart_yes"), b("❌ No", "p4:home")]]))
    await c.answer()


async def _restart():
    await asyncio.sleep(1.5)
    try:
        os.execv(sys.executable, [sys.executable] + sys.argv)
    except Exception:
        os._exit(1)  # Render will start it again


@admin_router.callback_query(F.data == "a:restart_yes")
async def restart_yes(c: CallbackQuery, bot: Bot):
    await db.set("restart_by", c.from_user.id)
    await show(c, "🔄 Restarting… back in a few seconds.", None)
    await c.answer()
    await send_log(bot, f"#restart 🔄 Manual restart by <code>{c.from_user.id}</code>")
    spawn(_restart())


# ======================= admins (same permissions as the owner, 5 per page) =======================
MAX_ADMINS = 50


async def admins_view(page: int = 0):
    total = await db.admins.count_documents({})
    page, nav = pager("ad:pg", page, total)
    docs = await db.admins.find().sort("at", 1).skip(page * PER_PAGE).limit(PER_PAGE).to_list(PER_PAGE)
    ids = [d["_id"] for d in docs]
    names = ({u["_id"]: u.get("name") for u in await db.users.find({"_id": {"$in": ids}}).to_list(len(ids))}
             if ids else {})
    lines = ["👑 <b>Owner(s)</b>"] + [f"• <code>{i}</code>" for i in config.OWNER_IDS]
    lines += ["", f"🛡 <b>Admins</b> ({total})"]
    lines += [f"• {html.escape(names.get(i) or '—')} · <code>{i}</code>" for i in ids] or ["— none yet —"]
    text = ("👥 <b>Admins</b>\n\nAdmins get the same permissions as the owner "
            "(files, force sub, verification, settings).\n\n" + "\n".join(lines))
    rows = [[b(f"🗑 {(names.get(i) or str(i))[:20]}", f"ad:del:{i}:{page}")] for i in ids]
    if nav:
        rows.append(nav)
    rows.append([b("➕ Add Admin", "ad:add")])
    rows.append([b("⬅️ Back", "p4:home")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@admin_router.callback_query(F.data == "ad:menu")
async def admins_menu(c: CallbackQuery, state: FSMContext):
    await state.clear()
    text, kb = await admins_view(0)
    await show(c, text, kb)
    await c.answer()


@admin_router.callback_query(F.data.startswith("ad:pg:"))
async def admins_page(c: CallbackQuery):
    text, kb = await admins_view(int(c.data.split(":")[2]))
    await show(c, text, kb)
    await c.answer()


@admin_router.callback_query(F.data == "ad:add")
async def admin_add_ask(c: CallbackQuery, state: FSMContext):
    if await db.admins.count_documents({}) >= MAX_ADMINS:
        await c.answer(f"Maximum {MAX_ADMINS} admins.", show_alert=True)
        return
    await state.set_state(AdminForm.add)
    await show(c, "➕ <b>Add admin</b>\n\nSend the user's <b>numeric ID</b> "
                  "(or forward a message from them).\nThe user should have started the bot.",
               cancel_kb("p4", "ad:menu"))
    await c.answer()


@admin_router.message(AdminForm.add, not_cmd)
async def admin_add_got(m: Message, state: FSMContext, bot: Bot):
    uid = None
    o = m.forward_origin
    if o is not None and getattr(o, "type", None) == "user":
        uid = o.sender_user.id
    elif m.text and m.text.strip().isdigit():
        uid = int(m.text.strip())
    if uid is None:
        await m.answer("❌ Send the user's numeric ID (or forward a message from them).")
        return
    await state.clear()
    if db.is_admin(uid):
        text, kb = await admins_view(0)
        await m.answer("⚠️ Already an owner/admin.\n\n" + text, reply_markup=kb)
        return
    await db.add_admin(uid, m.from_user.id)
    await set_admin_commands(bot, uid)
    note = ""
    try:
        await bot.send_message(uid, "🎉 You are now an <b>admin</b> of this bot.\nOpen /start and tap ⚙️ Settings.")
    except Exception:
        note = "\n(They need to start the bot first.)"
    await send_log(bot, f"#admin_added 👥\n<code>{uid}</code> added by <code>{m.from_user.id}</code>")
    text, kb = await admins_view(0)
    await m.answer("✅ Admin added." + note + "\n\n" + text, reply_markup=kb)


@admin_router.callback_query(F.data.startswith("ad:del:"))
async def admin_remove(c: CallbackQuery, bot: Bot):
    parts = c.data.split(":")
    uid, page = int(parts[2]), int(parts[3]) if len(parts) > 3 else 0
    if await db.remove_admin(uid):
        await clear_admin_commands(bot, uid)
        await send_log(bot, f"#admin_removed 👥\n<code>{uid}</code> removed by <code>{c.from_user.id}</code>")
        await c.answer("Removed ✅")
    else:
        await c.answer("Owners can't be removed.", show_alert=True)
    text, kb = await admins_view(page)
    await show(c, text, kb)
