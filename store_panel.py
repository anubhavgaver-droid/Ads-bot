"""📁 File Store panel: DB channel, log channel, force sub, links (view / delete),
protect content, auto delete, welcome text."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from db import STATE, db
from ui import admin_filter, b, onoff

store_router = Router()
store_router.callback_query.filter(admin_filter)


def chan(key: str) -> str:
    return "✅" if db.get(key) else "❌"


def autodel_label() -> str:
    m = db.geti("autodel_minutes", 0)
    return "OFF ❌" if m <= 0 else f"{m}m"


def store_view():
    text = (
        "📁 <b>File Store</b>\n\n"
        f"🗄 DB channel: <code>{db.get('db_channel') or 'not set'}</code>\n"
        f"📜 Log channel: <code>{db.get('log_channel') or 'not set'}</code>\n"
        f"🛡 Protect: {onoff('protect_content')}  ·  ⏳ Auto delete: {autodel_label()}\n"
        f"🎞 Start sticker: {chan('start_sticker')}  ·  {db.geti('sticker_secs', 2)}s\n\n"
        "Commands: /genlink · /batch · /custom_batch")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [b(f"🗄 DB Channel {chan('db_channel')}", "c:db_channel:sp"),
         b(f"📜 Log Channel {chan('log_channel')}", "c:log_channel:sp")],
        [b("📢 Force Sub", "fs:menu"), b("🔗 Links", "sp:links")],
        [b(f"🛡 Protect: {onoff('protect_content')}", "t:protect_content:sp"),
         b(f"⏳ Auto Delete: {autodel_label()}", "s:autodel_minutes:sp")],
        [b(f"🎞 Start Sticker {chan('start_sticker')}", "k:start_sticker:sp"),
         b(f"⏱ Sticker Time ({db.geti('sticker_secs', 2)}s)", "s:sticker_secs:sp")],
        [b("📝 Welcome Text", "s:welcome:sp")],
        [b("⬅️ Back", "a:home")],
    ])
    return text, kb


# ---------- links list ----------
async def links_view():
    docs = await db.links.find().sort("created", -1).to_list(8)
    if not docs:
        return ("🔗 <b>Links</b>\n\nNo links yet. Use /genlink, /batch or /custom_batch.",
                InlineKeyboardMarkup(inline_keyboard=[[b("⬅️ Back", "sp:home")]]))
    lines = []
    for d in docs:
        n = len(d["ids"]) if "ids" in d else d["last"] - d["first"] + 1
        lines.append(f"• <code>{d['_id']}</code> · {d['kind']} · {n} file(s) · 👁 {d.get('views', 0)}\n"
                     f"  https://t.me/{STATE['bot']}?start=g_{d['_id']}")
    rows = [[b(f"🗑 {d['_id']}", f"d:{d['_id']}")] for d in docs]
    rows.append([b("⬅️ Back", "sp:home")])
    return ("🔗 <b>Latest links</b> (tap 🗑 to delete)\n\n" + "\n".join(lines),
            InlineKeyboardMarkup(inline_keyboard=rows))


@store_router.callback_query(F.data == "sp:home")
async def open_store(c: CallbackQuery, state: FSMContext):
    await state.clear()
    text, kb = store_view()
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer()


@store_router.callback_query(F.data == "sp:links")
async def open_links(c: CallbackQuery):
    text, kb = await links_view()
    await c.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    await c.answer()


@store_router.callback_query(F.data.startswith("d:"))
async def delete_link(c: CallbackQuery):
    await db.links.delete_one({"_id": c.data[2:]})
    text, kb = await links_view()
    await c.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    await c.answer("Deleted ✅")
