import asyncio
import hashlib
import hmac
import html
import json
import logging
import os
import secrets
import sqlite3
import time
from urllib.parse import parse_qsl

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, MenuButtonWebApp, Message,
                           WebAppInfo)

import config

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")
BASE = os.path.dirname(os.path.abspath(__file__))


# ======================= DATABASE =======================
class DB:
    def __init__(self, path):
        self.c = sqlite3.connect(path, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, name TEXT, username TEXT,
            coins INTEGER DEFAULT 0, ads_watched INTEGER DEFAULT 0,
            last_ad INTEGER DEFAULT 0, last_daily INTEGER DEFAULT 0,
            joined INTEGER, banned INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS files(
            code TEXT PRIMARY KEY, file_id TEXT, ftype TEXT, caption TEXT, added INTEGER);
        """)
        for col in ("verified_until", "last_start"):
            try:
                self.c.execute(f"ALTER TABLE users ADD COLUMN {col} INTEGER DEFAULT 0")
            except sqlite3.OperationalError:
                pass
        for k, v in config.DEFAULTS.items():
            self.c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, str(v)))
        self.c.commit()

    def get(self, k):
        r = self.c.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
        return r["value"] if r else ""

    def geti(self, k, d=0):
        try:
            return int(self.get(k))
        except ValueError:
            return d

    def set(self, k, v):
        self.c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, str(v)))
        self.c.commit()

    def user(self, uid):
        return self.c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

    def upsert(self, u):
        name = (u.get("first_name") or "User")[:64]
        self.c.execute(
            "INSERT OR IGNORE INTO users(id,name,username,joined) VALUES(?,?,?,?)",
            (u["id"], name, u.get("username"), int(time.time())))
        self.c.execute("UPDATE users SET name=?, username=? WHERE id=?",
                       (name, u.get("username"), u["id"]))
        self.c.commit()
        return self.user(u["id"])

    def all_ids(self):
        return [r["id"] for r in self.c.execute("SELECT id FROM users WHERE banned=0")]

    def stats(self):
        q = lambda s, *a: self.c.execute(s, a).fetchone()[0] or 0
        day = int(time.time()) - 86400
        return {
            "users": q("SELECT COUNT(*) FROM users"),
            "new24": q("SELECT COUNT(*) FROM users WHERE joined>?", day),
            "ads": q("SELECT SUM(ads_watched) FROM users"),
            "coins": q("SELECT SUM(coins) FROM users"),
            "banned": q("SELECT COUNT(*) FROM users WHERE banned=1"),
        }


db = DB(config.DB_PATH)
STATE = {"bot": ""}  # bot username, filled at startup


# ======================= WEB SERVER =======================
def check_init_data(init_data: str):
    """Validate Telegram WebApp initData (HMAC). Returns user dict or None."""
    try:
        data = dict(parse_qsl(init_data, strict_parsing=True))
        got = data.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        secret = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        if time.time() - int(data.get("auth_date", 0)) > 86400:
            return None
        return json.loads(data["user"])
    except Exception:
        return None


async def auth(request):
    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest()
    u = check_init_data(body.get("initData", ""))
    if not u:
        raise web.HTTPUnauthorized()
    row = db.upsert(u)
    if row["banned"]:
        raise web.HTTPForbidden()
    return row


def me_payload(row):
    return {
        "ok": True, "bot": STATE["bot"], "name": row["name"], "coins": row["coins"],
        "ads_watched": row["ads_watched"],
        "reward": db.geti("reward", 5), "daily": db.geti("daily_bonus", 50),
        "cooldown": db.geti("cooldown", 30),
        "ads_enabled": db.get("ads_enabled") == "1" and bool(db.get("zone_id")),
    }


async def index(request):
    with open(os.path.join(BASE, "webapp", "index.html"), encoding="utf-8") as f:
        page = f.read()
    page = (page.replace("{{ZONE_ID}}", db.get("zone_id"))
                .replace("{{SDK_URL}}", db.get("sdk_url"))
                .replace("{{VERIFY_TAG}}", db.get("verify_tag"))
                .replace("{{INAPP}}", "true" if db.get("inapp_enabled") == "1" else "false"))
    return web.Response(text=page, content_type="text/html")


async def api_me(request):
    return web.json_response(me_payload(await auth(request)))


async def api_reward(request):
    row = await auth(request)
    if db.get("ads_enabled") != "1":
        return web.json_response({"ok": False, "error": "Ads are disabled right now."})
    now, cd = int(time.time()), db.geti("cooldown", 30)
    left = cd - (now - row["last_ad"])
    if left > 0:
        return web.json_response({"ok": False, "error": f"Please wait {left}s."})
    db.c.execute("UPDATE users SET coins=coins+?, ads_watched=ads_watched+1, last_ad=? WHERE id=?",
                 (db.geti("reward", 5), now, row["id"]))
    db.c.commit()
    return web.json_response(me_payload(db.user(row["id"])))


async def api_daily(request):
    row = await auth(request)
    now = int(time.time())
    left = 86400 - (now - row["last_daily"])
    if left > 0:
        return web.json_response({"ok": False, "error": f"Come back in {left // 3600}h {(left % 3600) // 60}m."})
    db.c.execute("UPDATE users SET coins=coins+?, last_daily=? WHERE id=?",
                 (db.geti("daily_bonus", 50), now, row["id"]))
    db.c.commit()
    return web.json_response(me_payload(db.user(row["id"])))


async def api_vstart(request):
    """Called right before the ad is shown (starts the minimum-watch timer)."""
    row = await auth(request)
    db.c.execute("UPDATE users SET last_start=? WHERE id=?", (int(time.time()), row["id"]))
    db.c.commit()
    return web.json_response({"ok": True})


async def api_verify(request):
    """Called after the ad finished: unlocks files for verify_minutes."""
    row = await auth(request)
    now = int(time.time())
    if not row["last_start"] or now - row["last_start"] < 5:
        return web.json_response({"ok": False, "error": "Ad not completed, try again."})
    until = now + db.geti("verify_minutes", 30) * 60
    db.c.execute("UPDATE users SET verified_until=?, last_start=0 WHERE id=?", (until, row["id"]))
    db.c.commit()
    return web.json_response({"ok": True, "bot": STATE["bot"]})


async def health(request):
    return web.Response(text="ok")


async def keepalive():
    """Pings own /health so Render free tier doesn't sleep."""
    if not config.WEBAPP_URL:
        return
    url = config.WEBAPP_URL.rstrip("/") + "/health"
    async with aiohttp.ClientSession() as s:
        while True:
            await asyncio.sleep(600)
            try:
                await s.get(url, timeout=aiohttp.ClientTimeout(total=15))
            except Exception:
                pass


# ======================= BOT: USER SIDE =======================
user_router = Router()


def app_kb():
    if not config.WEBAPP_URL:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🚀 Open App", web_app=WebAppInfo(url=config.WEBAPP_URL))]])


async def send_file(bot: Bot, chat_id: int, f):
    send = {"document": bot.send_document, "video": bot.send_video,
            "photo": bot.send_photo, "audio": bot.send_audio}[f["ftype"]]
    await send(chat_id, f["file_id"], caption=f["caption"] or None)


@user_router.message(CommandStart())
async def start(m: Message, command: CommandObject, bot: Bot):
    row = db.upsert({"id": m.from_user.id, "first_name": m.from_user.first_name,
                     "username": m.from_user.username})
    if row["banned"]:
        return
    arg = command.args or ""
    if arg.startswith("f_"):
        code = arg[2:]
        f = db.c.execute("SELECT * FROM files WHERE code=?", (code,)).fetchone()
        if not f:
            await m.answer("❌ File not found or removed.")
            return
        gate_off = db.get("ads_enabled") != "1" or not db.get("zone_id")
        if gate_off or row["verified_until"] > time.time():
            await send_file(bot, m.chat.id, f)
            return
        mins = db.geti("verify_minutes", 30)
        url = config.WEBAPP_URL.rstrip("/") + "/?verify=" + code
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Watch Ad & Verify", web_app=WebAppInfo(url=url))]])
        await m.answer(f"🔒 Watch one short ad to unlock this file.\n"
                       f"Once verified, you get free access for <b>{mins} minutes</b>.", reply_markup=kb)
        return
    text = db.get("welcome").replace("{name}", html.escape(m.from_user.first_name or "User"))
    await m.answer(text, reply_markup=app_kb())


@user_router.message(Command("app"))
async def app_cmd(m: Message):
    await m.answer("Tap below 👇", reply_markup=app_kb())


# ======================= BOT: ADMIN PANEL =======================
admin_router = Router()
admin_router.message.filter(F.from_user.id.in_(config.ADMIN_IDS))
admin_router.callback_query.filter(F.from_user.id.in_(config.ADMIN_IDS))


class Form(StatesGroup):
    value = State()


NUMERIC = {"reward", "cooldown", "daily_bonus", "verify_minutes"}
LABELS = {
    "zone_id": "Monetag Zone ID", "sdk_url": "Monetag SDK URL",
    "reward": "Reward per ad (coins)", "cooldown": "Cooldown (seconds)",
    "daily_bonus": "Daily bonus (coins)", "verify_minutes": "Verify validity (minutes)", "verify_tag": "Verification tag (HTML meta tag, or '-' to clear)",
    "welcome": "Welcome text (HTML ok, use {name})",
}


def b(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)


def onoff(k):
    return "ON ✅" if db.get(k) == "1" else "OFF ❌"


def panel():
    rows = [
        [b("📊 Stats", "a:stats"), b("📢 Broadcast", "a:bc")],
        [b(f"🎯 Rewarded Ads: {onoff('ads_enabled')}", "t:ads_enabled")],
        [b(f"📲 In-App Ads: {onoff('inapp_enabled')}", "t:inapp_enabled")],
        [b("🆔 Zone ID", "s:zone_id"), b("🔗 SDK URL", "s:sdk_url")],
        [b(f"💰 Reward ({db.get('reward')})", "s:reward"),
         b(f"⏱ Cooldown ({db.get('cooldown')}s)", "s:cooldown")],
        [b(f"🎁 Daily ({db.get('daily_bonus')})", "s:daily_bonus"), b("🏷 Verify Tag", "s:verify_tag")],
        [b(f"⏳ Unlock Time ({db.get('verify_minutes')}m)", "s:verify_minutes")],
        [b("📝 Welcome Text", "s:welcome"), b("🚫 Ban / Unban", "a:ban")],
    ]
    if config.WEBAPP_URL:
        rows.append([InlineKeyboardButton(text="🌐 Open Mini App", web_app=WebAppInfo(url=config.WEBAPP_URL))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def panel_text():
    zone = db.get("zone_id") or "❗ not set"
    return (f"⚙️ <b>Admin Panel</b> · v{config.VERSION}\n\n🆔 Zone: <code>{html.escape(zone)}</code>\n"
            f"🌐 URL: <code>{html.escape(config.WEBAPP_URL or 'not set')}</code>")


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
    db.set(k, "0" if db.get(k) == "1" else "1")
    await c.message.edit_reply_markup(reply_markup=panel())
    await c.answer("Updated ✅")


@admin_router.callback_query(F.data == "a:stats")
async def stats(c: CallbackQuery):
    s = db.stats()
    t = (f"📊 <b>Stats</b>\n\n👥 Users: <b>{s['users']}</b> (+{s['new24']} in 24h)\n"
         f"📺 Ads watched: <b>{s['ads']}</b>\n🪙 Coins given: <b>{s['coins']}</b>\n🚫 Banned: <b>{s['banned']}</b>")
    await c.message.edit_text(t, reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[b("🔄 Refresh", "a:stats"), b("⬅️ Back", "a:home")]]))
    await c.answer()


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
        db.set(k, v)
        await m.answer("✅ Saved.\n\n" + panel_text(), reply_markup=panel())

    elif kind == "ban":
        t = (m.text or "").strip()
        if not t.isdigit() or not db.user(int(t)):
            await m.answer("❌ User not found.", reply_markup=panel())
            return
        db.c.execute("UPDATE users SET banned = 1 - banned WHERE id=?", (int(t),))
        db.c.commit()
        st = "BANNED 🚫" if db.user(int(t))["banned"] else "UNBANNED ✅"
        await m.answer(f"User <code>{t}</code> is now {st}", reply_markup=panel())

    elif kind == "bc":
        ids = db.all_ids()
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


@admin_router.message(F.document | F.video | F.photo | F.audio)
async def add_file(m: Message):
    """Admin sends any file to the bot -> gets a gated share link."""
    if m.document:
        t, fid = "document", m.document.file_id
    elif m.video:
        t, fid = "video", m.video.file_id
    elif m.audio:
        t, fid = "audio", m.audio.file_id
    else:
        t, fid = "photo", m.photo[-1].file_id
    code = secrets.token_urlsafe(6)
    db.c.execute("INSERT INTO files VALUES(?,?,?,?,?)",
                 (code, fid, t, m.caption or "", int(time.time())))
    db.c.commit()
    await m.answer(f"✅ File saved.\n\n🔗 Share link:\n<code>https://t.me/{STATE['bot']}?start=f_{code}</code>")


# ======================= MAIN =======================
async def main():
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN missing")

    app = web.Application()
    app.add_routes([
        web.get("/", index), web.get("/health", health),
        web.post("/api/me", api_me), web.post("/api/reward", api_reward),
        web.post("/api/daily", api_daily),
        web.post("/api/vstart", api_vstart), web.post("/api/verify", api_verify),
    ])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.PORT).start()
    log.info("Web server on :%s", config.PORT)

    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(admin_router)
    dp.include_router(user_router)

    STATE["bot"] = (await bot.me()).username
    await bot.delete_webhook(drop_pending_updates=True)
    if config.WEBAPP_URL:
        try:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(
                text="Open App", web_app=WebAppInfo(url=config.WEBAPP_URL)))
        except Exception as e:
            log.warning("menu button: %s", e)

    asyncio.create_task(keepalive())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
