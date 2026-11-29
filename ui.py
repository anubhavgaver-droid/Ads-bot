"""Small shared helpers (no business logic). Keeps the panels clean and avoids circular imports."""
from aiogram import Bot
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BotCommand, BotCommandScopeChat, InlineKeyboardButton

from db import db
from meta import TIMERS, fmt_value

PER_PAGE = 5  # list items per page (each item can have 2 buttons -> max 10 buttons + navigation)


class Form(StatesGroup):
    """Waiting for the admin to type / forward / send something for a setting."""
    value = State()


def admin_filter(event) -> bool:
    """True for owners + admins added from the bot (checked live, so changes apply instantly)."""
    u = getattr(event, "from_user", None)
    return bool(u and db.is_admin(u.id))


def b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def tick(label: str, on) -> str:
    """✅ when ON / set, ❌ when OFF / not set."""
    return f"{'✅' if on else '❌'} {label}"


def timer_btn(key: str, panel: str, on=None) -> InlineKeyboardButton:
    """Button that shows the current timer; tapping it opens the quick-pick menu."""
    icon, label, unit, *_ = TIMERS[key]
    value = fmt_value(unit, db.geti(key))
    text = f"{icon} {label} ({value})" if on is None else f"{tick(label, on)} ({value})"
    return b(text, f"tm:{key}:{panel}")


def pager(prefix: str, page: int, total: int):
    """Returns (clamped page, navigation row or None). Callback: <prefix>:<page>."""
    pages = max(1, -(-total // PER_PAGE))
    page = max(0, min(page, pages - 1))
    nav = None
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(b("⬅️ Back", f"{prefix}:{page - 1}"))
        nav.append(b(f"{page + 1}/{pages}", "noop"))
        if page < pages - 1:
            nav.append(b("Next ➡️", f"{prefix}:{page + 1}"))
    return page, nav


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
