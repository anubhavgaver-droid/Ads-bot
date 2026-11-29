"""Admin panel (/admin): everything is managed with buttons."""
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
from aiogram.types import (CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message, WebAppInfo)

import config
from db import STATE, db, spawn

log = logging.getLogger("admin")

admin_router = Router()
admin_router.message.filter(F.from_user.id.in_(config.ADMIN_IDS))
admin_router.callback_query.filter(F.from_user.id.in_(config.ADMIN_IDS))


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
    """Runs on every start/deploy/restart."""
    await send_log(
        bot,
        f"#restart ♻️ <b>Bot started / deployed</b>\n"
        f"v{config.VERSION} · @{STATE['bot']}\n"
        f"🕒 {time.strftime('%d %b %Y, %H:%M:%S', time.gmtime())} UTC")
    rb = db.geti("restart_by")
    if rb:
        await db.set("restart_by", "")
        try:
            await bot.send_message(rb, "✅ Bot restarted successfully.")
        except Exception:
            pass


# ======================= panel =======================
class Form(StatesGroup):
    value = State()


NUMERIC = {"reward", "cooldown", "daily_bonus", "verify_minutes", "autodel_minutes"}
LABELS = {
    "zone_id": "Monetag Zone ID", "sdk_url": "Monetag SDK URL",
    "reward": "Reward per ad (coins)", "cooldown": "Cooldown (seconds)",
    "daily_bonus": "Daily bonus (coins)", "verify_minutes": "Verify validity (minutes)",
    "autodel_minutes": "Auto delete time in minutes (0 = OFF)",
    "verify_tag": "Verification tag (HTML meta tag, or '-' to clear)",
    "welcome": "Welcome text (HTML ok, use {name})",
}
CHANNELS = {"db_channel": "🗄 DB Channel", "log_channel": "📜 Log Channel"}


def b(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)


def onoff(k):
    return "ON ✅" if db.get(k) == "1" else "OFF ❌"


def chan(k):
    return "✅" if db.get(k) else "❌"


def autodel_label():
    m = db.geti("autodel_minutes", 0)
    return "OFF ❌" if m <= 0 else f"{m}m"


def panel():
    rows = [
        [b("📊 Stats", "a:stats"), b("📢 Broadcast", "a:bc")],
        [b(f"🗄 DB Channel {chan('db_channel')}", "c:db_channel"),
         b(f"📜 Log Channel {chan('log_channel')}", "c:log_channel")],
        [b("🔗 Links", "a:links"), b("🚫 Ban / Unban", "a:ban")],
        [b(f"🛡 Protect: {onoff('protect_content')}", "t:protect_content"),
         b(f"⏳ Auto Delete: {autodel_label()}", "s:autodel_minutes")],
        [b(f"🔐 File Verify (Ad): {onoff('verify_enabled')}", "t:verify_enabled")],
        [b(f"🎮 Rewards / Coins: {onoff('ads_enabled')}", "t:ads_enabled")],
        [b(f"📲 In-App Ads: {onoff('inapp_enabled')}", "t:inapp_enabled")],
        [b("🆔 Zone ID", "s:zone_id"), b("🔗 SDK URL", "s:sdk_url")],
        [b(f"⏳ Unlock Time ({db.get('verify_minutes')}m)", "s:verify_minutes"),
         b("🏷 Verify Tag", "s:verify_tag")],
        [b(f"💰 Reward ({db.get('reward')})", "s:reward"), b(f"⏱ Cooldown ({db.get('cooldown')}s)", "s:cooldown")],
        [b(f"🎁 Daily ({db.get('daily_bonus')})", "s:daily_bonus"), b("📝 Welcome Text", "s:welcome")],
        [b("📢 Force Sub", "fs:menu"), b("🔄 Restart Bot", "a:restart")],
    ]
    if config.WEBAPP_URL and db.get("ads_enabled") == "1":
        rows.append([InlineKeyboardButton(text="🌐 Open Mini App", web_app=WebAppInfo(url=config.WEBAPP_URL))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def panel_text():
    zone = db.get("zone_id") or "❗ not set"
    return (f"⚙️ <b>Admin Panel</b> · v{config.VERSION}\n\n"
            f"🆔 Zone: <code>{html.escape(zone)}</code>\n"
            f"🗄 DB channel: <code>{db.get('db_channel') or 'not set'}</code>\n"
            f"📜 Log channel: <code>{db.get('log_channel') or 'not set'}</code>\n\n"
            f"🛡 Protect: {onoff('protect_content')} · ⏳ Auto delete: {autodel_label()}\n\n"
            f"Commands: /genlink · /batch · /custom_batch")


@admin_router.message(Command("admin"))
async def admin_cmd(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(panel_text(), reply_markup=panel())


@admin_router.callback_query(F.data == "a:home")
async def home(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await c.message.edit_text(panel_text(), reply_markup=panel())
    await c.answer()


@admin_router.callback_query(F.data.startswith("t:"))
async def toggle(c: CallbackQuery):
    k = c.data[2:]
    await db.set(k, "0" if db.get(k) == "1" else "1")
    await c.message.edit_reply_markup(reply_markup=panel())
    await c.answer("Updated ✅")


@admin_router.callback_query(F.data == "a:stats")
async def stats(c: CallbackQuery):
    s = await db.stats()
    t = (f"📊 <b>Stats</b>\n\n👥 Users: <b>{s['users']}</b> (+{s['new24']} in 24h)\n"
         f"🔗 Links: <b>{s['links']}</b> · 📢 Force-sub: <b>{s['fsub']}</b>\n📺 Ads watched: <b>{s['ads']}</b>\n"
         f"🪙 Coins given: <b>{s['coins']}</b>\n🚫 Banned: <b>{s['banned']}</b>")
    await c.message.edit_text(t, reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[b("🔄 Refresh", "a:stats"), b("⬅️ Back", "a:home")]]))
    await c.answer()


# ---------- links list ----------
async def links_view():
    docs = await db.links.find().sort("created", -1).to_list(8)
    if not docs:
        return ("🔗 <b>Links</b>\n\nNo links yet. Use /genlink, /batch or /custom_batch.",
                InlineKeyboardMarkup(inline_keyboard=[[b("⬅️ Back", "a:home")]]))
    lines = []
    for d in docs:
        n = len(d["ids"]) if "ids" in d else d["last"] - d["first"] + 1
        lines.append(f"• <code>{d['_id']}</code> · {d['kind']} · {n} · 👁 {d.get('views', 0)}\n"
                     f"  https://t.me/{STATE['bot']}?start=g_{d['_id']}")
    rows = [[b(f"🗑 {d['_id']}", f"d:{d['_id']}")] for d in docs]
    rows.append([b("⬅️ Back", "a:home")])
    return "🔗 <b>Latest links</b> (tap 🗑 to delete)\n\n" + "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@admin_router.callback_query(F.data == "a:links")
async def links_list(c: CallbackQuery):
    text, kb = await links_view()
    await c.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    await c.answer()


@admin_router.callback_query(F.data.startswith("d:"))
async def link_del(c: CallbackQuery):
    await db.links.delete_one({"_id": c.data[2:]})
    text, kb = await links_view()
    await c.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    await c.answer("Deleted ✅")


# ---------- restart ----------
@admin_router.callback_query(F.data == "a:restart")
async def restart_ask(c: CallbackQuery):
    await c.message.edit_text("🔄 Restart the bot now?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [b("✅ Yes, restart", "a:restart_yes"), b("❌ No", "a:home")]]))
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
    await c.message.edit_text("🔄 Restarting… back in a few seconds.")
    await c.answer()
    await send_log(bot, f"#restart 🔄 Manual restart by <code>{c.from_user.id}</code>")
    spawn(_restart())


# ---------- input flows ----------
back_kb = InlineKeyboardMarkup(inline_keyboard=[[b("❌ Cancel", "a:home")]])


@admin_router.callback_query(F.data.startswith("s:"))
async def ask_setting(c: CallbackQuery, state: FSMContext):
    k = c.data[2:]
    await state.set_state(Form.value)
    await state.update_data(kind="set", key=k)
    cur = html.escape(db.get(k)) or "—"
    await c.message.edit_text(f"✏️ Send new value for <b>{LABELS[k]}</b>\n\nCurrent:\n<code>{cur}</code>",
                              reply_markup=back_kb)
    await c.answer()


@admin_router.callback_query(F.data.startswith("c:"))
async def ask_channel(c: CallbackQuery, state: FSMContext):
    k = c.data[2:]
    await state.set_state(Form.value)
    await state.update_data(kind="chan", key=k)
    await c.message.edit_text(
        f"{CHANNELS[k]}\n\nCurrent: <code>{db.get(k) or 'not set'}</code>\n\n"
        "Add the bot as <b>admin</b> in the channel, then <b>forward any message</b> from that channel here "
        "(or send its ID like <code>-100123…</code>).\nSend <code>-</code> to remove.",
        reply_markup=back_kb)
    await c.answer()


@admin_router.callback_query(F.data == "a:bc")
async def ask_bc(c: CallbackQuery, state: FSMContext):
    await state.set_state(Form.value)
    await state.update_data(kind="bc")
    await c.message.edit_text("📢 Send the message to broadcast (text / photo / anything).", reply_markup=back_kb)
    await c.answer()


@admin_router.callback_query(F.data == "a:ban")
async def ask_ban(c: CallbackQuery, state: FSMContext):
    await state.set_state(Form.value)
    await state.update_data(kind="ban")
    await c.message.edit_text("🚫 Send the user ID to ban / unban (toggle).", reply_markup=back_kb)
    await c.answer()


@admin_router.message(Form.value)
async def got_value(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    kind = d.get("kind")
    await state.clear()

    if kind == "set":
        k, v = d["key"], (m.text or "").strip()
        if k in NUMERIC and not v.isdigit():
            await m.answer("❌ Numbers only.", reply_markup=panel())
            return
        if k == "verify_tag" and v == "-":
            v = ""
        await db.set(k, v)
        await m.answer("✅ Saved.\n\n" + panel_text(), reply_markup=panel())

    elif kind == "chan":
        k, v = d["key"], (m.text or "").strip()
        if v == "-":
            await db.set(k, "")
            await m.answer(f"✅ {CHANNELS[k]} removed.\n\n" + panel_text(), reply_markup=panel())
            return
        cid = None
        o = m.forward_origin
        if o is not None and getattr(o, "type", None) == "channel":
            cid = o.chat.id
        elif re.fullmatch(r"-?\d+", v):
            cid = int(v)
        if cid is None:
            await m.answer("❌ Forward a message from the channel, or send its ID.", reply_markup=panel())
            return
        try:
            me = await bot.get_chat_member(cid, bot.id)
            if me.status not in ("administrator", "creator"):
                raise ValueError("not admin")
            chat = await bot.get_chat(cid)
        except Exception:
            await m.answer("❌ Bot is not admin in that channel (or the ID is wrong). "
                           "Add the bot as admin and try again.", reply_markup=panel())
            return
        await db.set(k, cid)
        if k == "log_channel":
            await send_log(bot, "✅ #log_channel connected")
        await m.answer(f"✅ {CHANNELS[k]} set: <b>{html.escape(chat.title or str(cid))}</b>\n\n" + panel_text(),
                       reply_markup=panel())

    elif kind == "ban":
        t = (m.text or "").strip()
        u = await db.users.find_one({"_id": int(t)}) if t.isdigit() else None
        if not u:
            await m.answer("❌ User not found.", reply_markup=panel())
            return
        new = 0 if u.get("banned") else 1
        await db.users.update_one({"_id": u["_id"]}, {"$set": {"banned": new}})
        st = "BANNED 🚫" if new else "UNBANNED ✅"
        await m.answer(f"User <code>{t}</code> is now {st}", reply_markup=panel())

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
        await note.edit_text(f"✅ Broadcast done\nSent: {ok}\nFailed: {fail}", reply_markup=panel())
