"""🎮 Page 2 of the Settings panel: Mini App & Rewards (coins, daily bonus - for games etc. later)."""
from aiogram.types import InlineKeyboardButton, WebAppInfo

import config
from db import db
from ui import b, tick, timer_btn


def ads_page():
    """Returns (text, rows) - navigation is added by pages.render_page()."""
    on = db.get("ads_enabled") == "1"
    text = ("🎮 <b>Mini App & Rewards</b>\n\n"
            f"Rewards / Coins: {'ON ✅' if on else 'OFF ❌'}\n"
            "Users earn coins by watching ads and claiming the daily bonus in the mini app.\n"
            "Keep it OFF for a plain file store.")
    rows = [
        [b(tick("Rewards / Coins", on), "t:ads_enabled:p2")],
        [b(f"💰 Reward ({db.get('reward')})", "s:reward:p2"), timer_btn("cooldown", "p2")],
        [b(f"🎁 Daily Bonus ({db.get('daily_bonus')})", "s:daily_bonus:p2")],
    ]
    if config.WEBAPP_URL and on:
        rows.append([InlineKeyboardButton(text="🌐 Open Mini App", web_app=WebAppInfo(url=config.WEBAPP_URL))])
    return text, rows
