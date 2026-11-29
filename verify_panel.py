"""🔐 Verification panel: pick ONE mode (Monetag ad / Shortener / OFF), shortener settings, tutorials."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from db import STATE, db
from shortener import describe, shorten
from ui import admin_filter, b

verify_router = Router()
verify_router.callback_query.filter(admin_filter)

MODES = [("monetag", "🎯 Monetag Ad"), ("shortener", "🔗 Shortener"), ("off", "🚫 OFF")]
MODE_NAMES = {"monetag": "Monetag Ad", "shortener": "Shortener", "off": "OFF"}


def mark(v) -> str:
    return "✅" if v else "❌"


def verify_view():
    mode = db.get("verify_mode") or "monetag"
    steps = max(1, min(db.geti("sv_steps", 2), 2))
    gap, hours = db.geti("sv_gap_min", 60), db.geti("sv_access_hours", 24)
    if steps == 2:
        cycle = f"Verify 1/2 → free access {gap} min → Verify 2/2 → free access {hours} h"
    else:
        cycle = f"Verify 1/1 → free access {hours} h"
    text = (
        "🔐 <b>Verification</b>\n\n"
        f"Active: <b>{MODE_NAMES.get(mode, mode)}</b> <i>(only one runs at a time)</i>\n\n"
        f"🔗 Shortener 1: <code>{describe(db.get('sh1')) or 'not set'}</code>\n"
        f"🔗 Shortener 2: <code>{describe(db.get('sh2')) or 'uses Shortener 1'}</code>\n"
        f"📋 {cycle}\n"
        "🌙 Unfinished progress resets at midnight.")
    rows = [
        [b(("✅ " if mode == m else "") + label, f"vp:mode:{m}") for m, label in MODES],
        [b(f"🔗 Shortener 1 {mark(db.get('sh1'))}", "s:sh1:vp"), b(f"🔗 Shortener 2 {mark(db.get('sh2'))}", "s:sh2:vp")],
        [b(f"🔢 Steps ({steps})", "s:sv_steps:vp"), b(f"⏳ Gap ({gap}m)", "s:sv_gap_min:vp")],
        [b(f"🕒 Access ({hours}h)", "s:sv_access_hours:vp"), b(f"⏱ Min Time ({db.geti('sv_min_secs', 20)}s)", "s:sv_min_secs:vp")],
        [b(f"🎓 Monetag Tutorial {mark(db.get('tut_monetag'))}", "s:tut_monetag:vp"),
         b(f"🎓 Shortener Tutorial {mark(db.get('tut_shortener'))}", "s:tut_shortener:vp")],
        [b("🧪 Test Shortener", "vp:test")],
        [b("⬅️ Back", "a:home")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@verify_router.callback_query(F.data == "vp:home")
async def open_verify(c: CallbackQuery, state: FSMContext):
    await state.clear()
    text, kb = verify_view()
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer()


@verify_router.callback_query(F.data.startswith("vp:mode:"))
async def set_mode(c: CallbackQuery):
    mode = c.data.split(":")[2]
    if mode not in MODE_NAMES:
        await c.answer()
        return
    if mode == "shortener" and not db.get("sh1"):
        await c.answer("Set Shortener 1 first.", show_alert=True)
        return
    await db.set("verify_mode", mode)
    text, kb = verify_view()
    try:
        await c.message.edit_text(text, reply_markup=kb)
    except Exception:
        pass
    await c.answer(f"Mode: {MODE_NAMES[mode]}")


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
