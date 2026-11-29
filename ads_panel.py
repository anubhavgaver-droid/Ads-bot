"""📺 Ads panel (Monetag): zone, SDK, file verification, unlock time, rewards / coins, in-app ads."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

import config
from db import db
from ui import admin_filter, b, onoff

ads_router = Router()
ads_router.callback_query.filter(admin_filter)


def ads_view():
    zone = db.get("zone_id") or "❗ not set"
    text = (
        "📺 <b>Ads Settings</b> · Monetag\n\n"
        f"🆔 Zone: <code>{zone}</code>\n"
        f"🔐 File verify: {onoff('verify_enabled')}  ·  unlock {db.get('verify_minutes')} min\n"
        f"🎮 Rewards: {onoff('ads_enabled')}  ·  📲 In-app: {onoff('inapp_enabled')}")
    rows = [
        [b(f"🔐 File Verify (Ad): {onoff('verify_enabled')}", "t:verify_enabled:ap")],
        [b(f"⏳ Unlock Time ({db.get('verify_minutes')}m)", "s:verify_minutes:ap"),
         b("🏷 Verify Tag", "s:verify_tag:ap")],
        [b("🆔 Zone ID", "s:zone_id:ap"), b("🔗 SDK URL", "s:sdk_url:ap")],
        [b(f"🎮 Rewards: {onoff('ads_enabled')}", "t:ads_enabled:ap"),
         b(f"📲 In-App: {onoff('inapp_enabled')}", "t:inapp_enabled:ap")],
        [b(f"💰 Reward ({db.get('reward')})", "s:reward:ap"),
         b(f"⏱ Cooldown ({db.get('cooldown')}s)", "s:cooldown:ap")],
        [b(f"🎁 Daily Bonus ({db.get('daily_bonus')})", "s:daily_bonus:ap")],
    ]
    if config.WEBAPP_URL and db.get("ads_enabled") == "1":
        rows.append([InlineKeyboardButton(text="🌐 Open Mini App", web_app=WebAppInfo(url=config.WEBAPP_URL))])
    rows.append([b("⬅️ Back", "a:home")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@ads_router.callback_query(F.data == "ap:home")
async def open_ads(c: CallbackQuery, state: FSMContext):
    await state.clear()
    text, kb = ads_view()
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer()
