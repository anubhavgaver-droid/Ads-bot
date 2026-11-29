"""Entry point:  python bot.py"""
import asyncio
import html
import logging
import platform
import time

from aiogram import Bot, Dispatcher, F, Router
from aiogram import __version__ as AIOGRAM_VERSION
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BotCommand, BotCommandScopeChat, CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, MenuButtonDefault, MenuButtonWebApp,
                           Message, WebAppInfo)
from aiohttp import web

import config
from admin import admin_router, announce_start, log_new_user
from ads_panel import ads_router
from db import STATE, db, spawn
from fsub import fsub_admin_router, fsub_router, missing_channels, send_prompt
from linkcrypt import decode_payload
from links import autodelete_loop, exists, links_router
from store_panel import store_router
from ui import ADMIN_COMMANDS
from verify import handle_token, proceed
from verify_panel import verify_router
from web import keepalive, make_app

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

user_router = Router()


def app_kb():
    """'Open App' button only when the rewards mini app is switched ON."""
    if not config.WEBAPP_URL or db.get("ads_enabled") != "1":
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🚀 Open App", web_app=WebAppInfo(url=config.WEBAPP_URL))]])


def welcome_text(first_name):
    return db.get("welcome").replace("{name}", html.escape(first_name or "User"))


def home_kb(uid=0):
    rows = [[InlineKeyboardButton(text="ℹ️ About", callback_data="u:about"),
             InlineKeyboardButton(text="✨ Features", callback_data="u:features")]]
    if db.is_admin(uid):  # only owners / admins see this
        rows.append([InlineKeyboardButton(text="⚙️ Settings", callback_data="a:home")])
    if config.WEBAPP_URL and db.get("ads_enabled") == "1":
        rows.append([InlineKeyboardButton(text="🚀 Open App", web_app=WebAppInfo(url=config.WEBAPP_URL))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


BACK_KB = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Back", callback_data="u:home")]])


def about_text():
    return (f"ℹ️ <b>About</b>\n\n"
            f"🤖 Bot: @{STATE['bot']}\n"
            f"📦 Version: <code>v{config.VERSION}</code>\n"
            f"🐍 Python: <code>{platform.python_version()}</code>\n"
            f"🍃 MongoDB: <code>{STATE.get('mongo', '?')}</code>\n"
            f"⚙️ aiogram: <code>{AIOGRAM_VERSION}</code>")


FEATURES_TEXT = (
    "✨ <b>Features</b>\n\n"
    "🔗 <b>Gen Link</b> — one link for a single file\n"
    "📦 <b>Batch</b> — one link for a whole range of channel posts\n"
    "🗂 <b>Custom Batch</b> — pick any files, get one link\n"
    "🔐 <b>Encrypted links</b> — AES-256, nobody can decode them\n"
    "✅ <b>Quick verification</b> — short ad or short link, then free access\n"
    "🛡 <b>Protect content</b> — no forwarding / saving (optional)\n"
    "⏳ <b>Auto delete</b> — files vanish after a set time (optional)\n"
    "❌ <b>Cancel</b> — stop a delivery anytime\n"
    "📢 <b>Force Subscribe</b> — join channels first (normal or request)\n\n"
    "🚧 <i>New &amp; more features coming soon…</i>")


@user_router.callback_query(F.data == "u:home")
async def cb_home(c: CallbackQuery):
    await c.message.edit_text(welcome_text(c.from_user.first_name), reply_markup=home_kb(c.from_user.id))
    await c.answer()


@user_router.callback_query(F.data == "u:about")
async def cb_about(c: CallbackQuery):
    await c.message.edit_text(about_text(), reply_markup=BACK_KB)
    await c.answer()


@user_router.callback_query(F.data == "u:features")
async def cb_features(c: CallbackQuery):
    await c.message.edit_text(FEATURES_TEXT, reply_markup=BACK_KB)
    await c.answer()


async def start_sticker(bot: Bot, chat_id: int):
    """Show the start sticker for N seconds, then delete it (works for /start and deep links)."""
    sid = db.get("start_sticker")
    if not sid:
        return
    secs = max(1, min(db.geti("sticker_secs", 2), 15))
    try:
        msg = await bot.send_sticker(chat_id, sid)
    except Exception as e:
        log.warning("start sticker: %s", e)
        return
    await asyncio.sleep(secs)
    try:
        await msg.delete()
    except Exception:
        pass


@user_router.message(CommandStart())
async def start(m: Message, command: CommandObject, bot: Bot):
    row, is_new = await db.upsert({"id": m.from_user.id, "first_name": m.from_user.first_name,
                                   "username": m.from_user.username})
    if is_new:
        spawn(log_new_user(bot, m.from_user))
    if row.get("banned"):
        return

    st = spawn(start_sticker(bot, m.chat.id))  # sticker plays while everything else is prepared
    arg = command.args or ""
    if arg:
        if decode_payload(arg) is None and arg.startswith("vf_"):  # back from the shortener
            await st
            await handle_token(bot, m.from_user.id, m.chat.id, arg[3:])
            return
        # every other deep link is an encrypted file-link payload
        valid, missing = await asyncio.gather(exists(arg), missing_channels(bot, m.from_user.id))
        await st
        if not valid:
            await m.answer("❌ This link is invalid or has been removed.")
            return
        if missing:  # force subscribe
            await send_prompt(bot, m.chat.id, missing, arg)
            return
        await proceed(bot, m.from_user.id, arg)  # ad verification -> delivery
        return

    await st
    await m.answer(welcome_text(m.from_user.first_name), reply_markup=home_kb(m.from_user.id))


@user_router.message(Command("app"))
async def app_cmd(m: Message):
    kb = app_kb()
    await m.answer("Tap below 👇" if kb else "App is not available right now.", reply_markup=kb)


async def setup_commands(bot: Bot):
    try:
        await bot.set_my_commands([BotCommand(command="start", description="Start the bot")])
        for aid in list(db.admin_ids):
            try:
                await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=aid))
            except Exception:
                pass  # admin hasn't started the bot yet
        if config.WEBAPP_URL and db.get("ads_enabled") == "1":
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(
                text="Open App", web_app=WebAppInfo(url=config.WEBAPP_URL)))
        else:
            await bot.set_chat_menu_button(menu_button=MenuButtonDefault())
    except Exception as e:
        log.warning("setup_commands: %s", e)


async def main():
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN missing")
    if not config.MONGO_URI:
        raise SystemExit("MONGO_URI missing")
    await db.init(config.MONGO_URI, config.DB_NAME)
    log.info("MongoDB connected")

    runner = web.AppRunner(make_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.PORT).start()
    log.info("Web server on :%s", config.PORT)

    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    # order matters: admin panel first, then link commands, then normal users
    dp.include_router(admin_router)
    dp.include_router(store_router)
    dp.include_router(ads_router)
    dp.include_router(verify_router)
    dp.include_router(fsub_admin_router)
    dp.include_router(links_router)
    dp.include_router(fsub_router)
    dp.include_router(user_router)

    STATE["obj"] = bot
    STATE["bot"] = (await bot.me()).username
    await bot.delete_webhook(drop_pending_updates=True)
    await setup_commands(bot)

    spawn(keepalive())
    spawn(autodelete_loop(bot))
    spawn(announce_start(bot))
    log.info("Bot @%s started (v%s)", STATE["bot"], config.VERSION)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
