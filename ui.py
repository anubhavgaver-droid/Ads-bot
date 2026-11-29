"""Small shared helpers (no business logic). Keeps the panels clean and avoids circular imports."""
from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeChat, InlineKeyboardButton

from db import db


def admin_filter(event) -> bool:
    """True for owners + admins added from the bot (checked live, so changes apply instantly)."""
    u = getattr(event, "from_user", None)
    return bool(u and db.is_admin(u.id))


def b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def onoff(key: str) -> str:
    return "ON ✅" if db.get(key) == "1" else "OFF ❌"


ADMIN_COMMANDS = [
    BotCommand(command="settings", description="Settings panel"),
    BotCommand(command="genlink", description="Link for a single file"),
    BotCommand(command="batch", description="Link for a range of channel posts"),
    BotCommand(command="custom_batch", description="Link for multiple files"),
]


async def set_admin_commands(bot: Bot, uid: int):
    try:
        await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=uid))
    except Exception:
        pass  # user hasn't started the bot yet


async def clear_admin_commands(bot: Bot, uid: int):
    try:
        await bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=uid))
    except Exception:
        pass
