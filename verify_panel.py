"""🔐 Page 1 of the Settings panel: Verification.

No verification yet  ->  [➕ Add Verification]  ->  choose  🎯 Monetag Ad  or  🔗 Shortener
Active verification  ->  all its settings (zone / token / in-app ads / timers / shortener / tutorial)
                         + [🔁 Change] [🗑 Remove]
Only one verification can be active at a time.
"""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from db import STATE, db
from meta import HINTS, LABELS
from shortener import describe, shorten
from ui import Form, admin_filter, b, tick, timer_btn

verify_router = Router()
verify_router.callback_query.filter(admin_filter)

MODE_NAMES = {"monetag": "Monetag Ad", "shortener": "Shortener"}


def verify_page():
    """Returns (text, rows) - navigation is added by pages.render_page()."""
    mode = db.get("verify_mode")
    if mode == "monetag":
        return _monetag()
    if mode == "shortener":
        return _shortener()
    text = ("🔐 <b>Verification</b>\n\n"
            "Active: ❌ <b>None</b> — users get files directly.\n\n"
            "Add a verification to protect your links:\n• a Monetag ad\n• or a short link (URL shortener)")
    return text, [[b("➕ Add Verification", "vp:add")]]


def _monetag():
    zone = db.get("zone_id")
    warn = "" if zone else "\n⚠️ Set the Zone ID — until then files are given without verification."
    text = ("🔐 <b>Verification</b>\n\nActive: ✅ <b>Monetag Ad</b>\n\n"
            f"🆔 Zone: <code>{zone or 'not set'}</code>\n"
            f"🔗 SDK: <code>{db.get('sdk_url')}</code>\n"
            f"📲 In-app ads: {'ON' if db.get('inapp_enabled') == '1' else 'OFF'}{warn}")
    rows = [
        [b(tick("Zone ID", zone), "s:zone_id:p1"), b("🔗 SDK URL", "s:sdk_url:p1")],
        [b(tick("Verify Tag", db.get("verify_tag")), "s:verify_tag:p1"),
         b(tick("In-App Ads", db.get("inapp_enabled") == "1"), "t:inapp_enabled:p1")],
        [timer_btn("verify_minutes", "p1")],
        [b(tick("Tutorial Video", db.get("tut_monetag")), "s:tut_monetag:p1")],
        [b("🔁 Change", "vp:add"), b("🗑 Remove", "vp:remove")],
    ]
    return text, rows


def _shortener():
    steps = max(1, min(db.geti("sv_steps", 2), 2))
    gap, hours = db.geti("sv_gap_min", 60), db.geti("sv_access_hours", 24)
    cycle = (f"Verify 1/2 → free access {gap} min → Verify 2/2 → free access {hours} h"
             if steps == 2 else f"Verify 1/1 → free access {hours} h")
    warn = "" if db.get("sh1") else "\n⚠️ Set Shortener 1 — users can't verify until then."
    text = ("🔐 <b>Verification</b>\n\nActive: ✅ <b>Shortener</b>\n\n"
            f"🔗 Shortener 1: <code>{describe(db.get('sh1')) or 'not set'}</code>\n"
            f"🔗 Shortener 2: <code>{describe(db.get('sh2')) or 'uses Shortener 1'}</code>\n"
            f"📋 {cycle}\n🌙 Unfinished progress resets at midnight (India time).{warn}")
    rows = [
        [b(tick("Shortener 1", db.get("sh1")), "s:sh1:p1"), b(tick("Shortener 2", db.get("sh2")), "s:sh2:p1")],
        [timer_btn("sv_steps", "p1"), timer_btn("sv_gap_min", "p1")],
        [timer_btn("sv_access_hours", "p1"), timer_btn("sv_min_secs", "p1")],
        [b(tick("Tutorial Video", db.get("tut_shortener")), "s:tut_shortener:p1"), b("🧪 Test", "vp:test")],
        [b("🔁 Change", "vp:add"), b("🗑 Remove", "vp:remove")],
    ]
    return text, rows


async def _show_page1(c: CallbackQuery):
    from pages import render_page  # lazy import (pages imports this module)
    text, kb = render_page("p1")
    try:
        await c.message.edit_text(text, reply_markup=kb)
    except Exception:
        pass


# ---------- add / change ----------
@verify_router.callback_query(F.data == "vp:add")
async def add(c: CallbackQuery):
    cur = db.get("verify_mode")
    text = ("➕ <b>Add Verification</b>\n\nChoose one — only one can be active at a time.\n"
            "(Choosing a new one replaces the current one.)")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [b(("✅ " if cur == "monetag" else "") + "🎯 Monetag Ad", "vp:pick:monetag"),
         b(("✅ " if cur == "shortener" else "") + "🔗 Shortener", "vp:pick:shortener")],
        [b("⬅️ Back", "p1:home")],
    ])
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer()


@verify_router.callback_query(F.data.startswith("vp:pick:"))
async def pick(c: CallbackQuery, state: FSMContext):
    mode = c.data.split(":")[2]
    if mode not in MODE_NAMES:
        await c.answer()
        return
    # first-time setup: ask for the required value, activate right after it is saved
    need = {"monetag": "zone_id", "shortener": "sh1"}[mode]
    if not db.get(need):
        await state.set_state(Form.value)
        await state.update_data(kind="set", key=need, back="p1", activate=mode)
        await c.message.edit_text(
            f"➕ <b>{MODE_NAMES[mode]}</b>\n\n✏️ Send <b>{LABELS[need]}</b> to activate it." + HINTS.get(need, ""),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[b("❌ Cancel", "p1:home")]]))
        await c.answer()
        return
    await db.set("verify_mode", mode)
    await _show_page1(c)
    await c.answer(f"{MODE_NAMES[mode]} activated ✅")


@verify_router.callback_query(F.data == "vp:remove")
async def remove(c: CallbackQuery):
    await db.set("verify_mode", "off")  # settings are kept, only the verification is switched off
    await _show_page1(c)
    await c.answer("Verification removed")


@verify_router.callback_query(F.data == "vp:test")
async def test_shortener(c: CallbackQuery):
    raw = db.get("sh1")
    if not raw:
        await c.answer("Set Shortener 1 first.", show_alert=True)
        return
    await c.answer("Testing…")
    url = await shorten(raw, f"https://t.me/{STATE['bot']}?start=test")
    if url:
        await c.message.answer(f"✅ <b>Shortener works!</b>\n\n{url}", disable_web_page_preview=True)
    else:
        await c.message.answer("❌ <b>Shortener test failed.</b>\nCheck the domain and API key "
                               "(or the API URL format) and try again.")
