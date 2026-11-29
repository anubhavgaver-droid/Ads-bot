"""Verification gate. Exactly one mode is active (Settings -> Verification):
    monetag   - mini-app ad (Monetag), access for `verify_minutes`
    shortener - 1 or 2 short-link steps (see svcycle.py)
    off       - no verification

Flow on a file link:  force-sub -> proceed() (this file) -> delivery
Shortener return:     shortener redirects to  t.me/<bot>?start=vf_<token>  -> handle_token()
"""
import logging
import secrets
import time
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

import config
from db import STATE, db
from links import deliver
from shortener import shorten
from svcycle import apply_step, needed_step

log = logging.getLogger("verify")


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(v, hi))


def _tutorial_row(key: str):
    url = db.get(key)
    if url.startswith(("http://", "https://")):
        return [InlineKeyboardButton(text="📺 How to Verify (Tutorial)", url=url)]
    return None


async def proceed(bot: Bot, uid: int, payload: str):
    """Verification (if switched on), then delivery."""
    row = await db.users.find_one({"_id": uid}) or {}
    if row.get("banned"):
        return
    mode = db.get("verify_mode") or "monetag"
    if mode == "shortener":
        await _shortener_gate(bot, uid, payload, row)
    elif mode == "monetag":
        await _monetag_gate(bot, uid, payload, row)
    else:
        await deliver(bot, uid, payload)


# ======================= Monetag (mini-app ad) =======================
async def _monetag_gate(bot: Bot, uid: int, payload: str, row: dict):
    gate_off = not db.get("zone_id") or not config.WEBAPP_URL
    if gate_off or row.get("verified_until", 0) > time.time():
        await deliver(bot, uid, payload)
        return
    mins = db.geti("verify_minutes", 30)
    url = config.WEBAPP_URL.rstrip("/") + "/?verify=" + payload
    rows = [[InlineKeyboardButton(text="✅ Click to Verify", web_app=WebAppInfo(url=url))]]
    tut = _tutorial_row("tut_monetag")
    if tut:
        rows.append(tut)
    await bot.send_message(
        uid, f"🔒 Verify once to unlock your files.\n"
             f"After verification you get free access for <b>{mins} minutes</b>.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


# ======================= Shortener =======================
async def _shortener_gate(bot: Bot, uid: int, payload: str, row: dict):
    steps = _clamp(db.geti("sv_steps", 2), 1, 2)
    now = int(time.time())
    need = needed_step(row, now, steps)
    if need == 0:  # still has access
        await deliver(bot, uid, payload)
        return

    raw = (db.get("sh2") if need == 2 else "") or db.get("sh1")
    if not raw:
        log.warning("shortener mode is ON but no shortener is set")
        await bot.send_message(uid, "⚠️ Verification is not set up yet. Please contact the admin.")
        return

    token = secrets.token_urlsafe(8)
    await db.vtokens.insert_one({"_id": token, "uid": uid, "step": need, "payload": payload, "created": now,
                                 "exp": datetime.utcnow() + timedelta(hours=1)})  # TTL index removes it
    short = await shorten(raw, f"https://t.me/{STATE['bot']}?start=vf_{token}")
    if not short:
        await db.vtokens.delete_one({"_id": token})
        await bot.send_message(uid, "⚠️ Verification service is busy. Please try again in a moment.")
        return

    gap, hours = db.geti("sv_gap_min", 60), db.geti("sv_access_hours", 24)
    if need < steps:
        reward = f"free access for <b>{gap} minutes</b> (then verification {need + 1}/{steps})"
    else:
        reward = f"free access for <b>{hours} hour(s)</b>"
    rows = [[InlineKeyboardButton(text=f"🔗 Verify {need}/{steps}", url=short)]]
    tut = _tutorial_row("tut_shortener")
    if tut:
        rows.append(tut)
    await bot.send_message(
        uid, f"🔒 <b>Verification {need}/{steps}</b>\n\n"
             "Open the button below and finish the page(s). You will come back here automatically.\n\n"
             f"After verification: {reward}.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def handle_token(bot: Bot, uid: int, chat_id: int, token: str):
    """User came back from the shortener via  /start vf_<token>."""
    tok = await db.vtokens.find_one({"_id": token})
    if not tok or tok["uid"] != uid:
        await bot.send_message(chat_id, "❌ This verification link is invalid or expired.\n"
                                        "Open your file link again to get a new one.")
        return
    await db.vtokens.delete_one({"_id": token})  # one-time use

    now = int(time.time())
    if now - tok["created"] < db.geti("sv_min_secs", 20):
        await bot.send_message(chat_id, "⚠️ Verification failed — please complete the verification link properly.\n"
                                        "Open your file link again to retry.")
        return

    steps = _clamp(db.geti("sv_steps", 2), 1, 2)
    gap, hours = db.geti("sv_gap_min", 60), db.geti("sv_access_hours", 24)
    step = max(1, tok["step"])
    await db.users.update_one({"_id": uid}, {"$set": apply_step(step, now, steps, gap, hours)})

    if step >= steps:
        msg = f"✅ <b>Verification complete!</b>\nYou have free access for the next <b>{hours} hour(s)</b>."
    else:
        msg = (f"✅ <b>Verification {step}/{steps} done!</b>\nFree access for <b>{gap} minutes</b>. "
               f"After that, verification {step + 1}/{steps} is needed.")
    await bot.send_message(chat_id, msg)
    if tok.get("payload"):
        await deliver(bot, uid, tok["payload"])
