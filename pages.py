"""ONE Settings panel with pages (Back / Next):
   1/4 🔐 Verification   2/4 🎮 Mini App & Rewards   3/4 📁 File Store   4/4 🛠 Manage
Each page module returns (text, rows); the navigation row is added here.
"""
from aiogram.types import InlineKeyboardMarkup

import config
from ads_panel import ads_page
from db import db
from store_panel import store_page
from ui import b
from verify_panel import verify_page


def manage_page():
    n = len(db.admin_ids)
    text = f"🛠 <b>Manage</b>\n\n👥 Owners & admins: <b>{n}</b>\n🤖 Version: <code>v{config.VERSION}</code>"
    rows = [
        [b(f"👥 Admins ({n})", "ad:menu"), b("📊 Stats", "a:stats")],
        [b("📢 Broadcast", "a:bc"), b("🚫 Ban / Unban", "a:ban")],
        [b("🔄 Restart Bot", "a:restart")],
    ]
    return text, rows


PAGES = [("p1", verify_page), ("p2", ads_page), ("p3", store_page), ("p4", manage_page)]
CODES = [code for code, _ in PAGES]


def render_page(code: str):
    """Returns (text, InlineKeyboardMarkup) for page p1..p4 with the Back / n/N / Next row."""
    if code not in CODES:
        code = "p1"
    i = CODES.index(code)
    text, rows = PAGES[i][1]()
    left = b("🏠 Home", "u:home") if i == 0 else b("⬅️ Back", f"{CODES[i - 1]}:home")
    right = b("🏠 Home", "u:home") if i == len(CODES) - 1 else b("Next ➡️", f"{CODES[i + 1]}:home")
    rows = rows + [[left, b(f"{i + 1}/{len(CODES)}", "noop"), right]]
    return f"⚙️ <b>Settings</b> · v{config.VERSION}\n\n{text}", InlineKeyboardMarkup(inline_keyboard=rows)
