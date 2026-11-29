"""Entry point:  python bot.py"""
import asyncio
import html
import logging
import time

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BotCommand, BotCommandScopeChat, InlineKeyboardButton,
                           InlineKeyboardMarkup, MenuButtonDefault, MenuButtonWebApp,
                           Message, WebAppInfo)
from aiohttp import web

import config
from admin import admin_router, announce_start, log_new_user
from db import STATE, db, spawn
from links import deliver, exists, links_router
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


@user_router.message(CommandStart())
async def start(m: Message, command: CommandObject, bot: Bot):
    row, is_new = await db.upsert({"id": m.from_user.id, "first_name": m.from_user.first_name,
                                   "username": m.from_user.username})
    if is_new:
        spawn(log_new_user(bot, m.from_user))
    if row.get("banned"):
        return

    arg = command.args or ""
    if arg.startswith("g_"):
        if not await exists(arg):
            await m.answer("❌ This link is invalid or has been removed.")
            return
        gate_off = (db.get("verify_enabled") != "1" or not db.get("zone_id") or not config.WEBAPP_URL)
        if gate_off or row.get("verified_until", 0) > time.time():
            await deliver(bot, m.chat.id, arg)
            return
        mins = db.geti("verify_minutes", 30)
        url = config.WEBAPP_URL.rstrip("/") + "/?verify=" + arg
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Click to Verify", web_app=WebAppInfo(url=url))]])
        await m.answer(f"🔒 Verify once to unlock your files.\n"
                       f"After verification you get free access for <b>{mins} minutes</b>.", reply_markup=kb)
        return

    text = db.get("welcome").replace("{name}", html.escape(m.from_user.first_name or "User"))
    await m.answer(text, reply_markup=app_kb())


@user_router.message(Command("app"))
async def app_cmd(m: Message):
    kb = app_kb()
    await m.answer("Tap below 👇" if kb else "App is not available right now.", reply_markup=kb)


async def setup_commands(bot: Bot):
    try:
        await bot.set_my_commands([BotCommand(command="start", description="Start the bot")])
        admin_cmds = [
            BotCommand(command="admin", description="Admin panel"),
            BotCommand(command="genlink", description="Link for single file"),
            BotCommand(command="batch", description="Link for a range of channel posts"),
            BotCommand(command="custom_batch", description="Link for multiple files"),
        ]
        for aid in config.ADMIN_IDS:
            try:
                await bot.set_my_commands(admin_cmds, scope=BotCommandScopeChat(chat_id=aid))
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
    dp.include_router(links_router)
    dp.include_router(user_router)

    STATE["obj"] = bot
    STATE["bot"] = (await bot.me()).username
    await bot.delete_webhook(drop_pending_updates=True)
    await setup_commands(bot)

    spawn(keepalive())
    spawn(announce_start(bot))
    log.info("Bot @%s started (v%s)", STATE["bot"], config.VERSION)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
