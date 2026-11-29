"""📁 Page 3 of the Settings panel: File Store.
DB / log channel, force sub, links (paginated), auto delete, start sticker, welcome text,
and Protect Content at the bottom."""
from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

import config
from db import db
from linkcrypt import link_url
from ui import PER_PAGE, admin_filter, b, pager, tick, timer_btn

store_router = Router()
store_router.callback_query.filter(admin_filter)


def store_page():
    """Returns (text, rows) - navigation is added by pages.render_page()."""
    protect = db.get("protect_content") == "1"
    text = ("📁 <b>File Store</b>\n\n"
            f"🗄 DB channel: <code>{db.get('db_channel') or 'not set'}</code>\n"
            f"📜 Log channel: <code>{db.get('log_channel') or 'not set'}</code>\n"
            f"📢 Force sub: <b>{db.fsub_n}</b>/{config.FSUB_MAX} channels\n\n"
            "Commands: /genlink · /batch · /custom_batch")
    rows = [
        [b(tick("DB Channel", db.get("db_channel")), "c:db_channel:p3"),
         b(tick("Log Channel", db.get("log_channel")), "c:log_channel:p3")],
        [b(f"📢 Force Sub ({db.fsub_n}/{config.FSUB_MAX})", "fs:menu"), b("🔗 Links", "lk:0")],
        [timer_btn("autodel_minutes", "p3", on=db.geti("autodel_minutes", 0) > 0)],
        [b(tick("Start Sticker", db.get("start_sticker")), "k:start_sticker:p3"), timer_btn("sticker_secs", "p3")],
        [b("📝 Welcome Text", "s:welcome:p3")],
        [b(tick("Protect Content", protect), "t:protect_content:p3")],  # kept at the bottom
    ]
    return text, rows


# ---------- links list (5 per page, Back / Next) ----------
async def links_view(page: int = 0):
    total = await db.links.count_documents({})
    if not total:
        return ("🔗 <b>Links</b>\n\nNo links yet. Use /genlink, /batch or /custom_batch.",
                InlineKeyboardMarkup(inline_keyboard=[[b("⬅️ Back", "p3:home")]]))
    page, nav = pager("lk", page, total)
    docs = await db.links.find().sort("created", -1).skip(page * PER_PAGE).limit(PER_PAGE).to_list(PER_PAGE)
    lines, rows = [], []
    for i, d in enumerate(docs, page * PER_PAGE + 1):
        n = len(d["ids"]) if "ids" in d else d["last"] - d["first"] + 1
        lines.append(f"{i}. {d['kind']} · {n} file(s) · 👁 {d.get('views', 0)}\n   {link_url(d['_id'])}")
        rows.append([b(f"🗑 Delete #{i}", f"d:{d['_id']}:{page}")])
    if nav:
        rows.append(nav)
    rows.append([b("⬅️ Back", "p3:home")])
    return (f"🔗 <b>Links</b> · {total} total (tap 🗑 to delete)\n\n" + "\n".join(lines),
            InlineKeyboardMarkup(inline_keyboard=rows))


async def _show_links(c: CallbackQuery, page: int):
    text, kb = await links_view(page)
    try:
        await c.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    except Exception:
        pass


@store_router.callback_query(F.data.startswith("lk:"))
async def open_links(c: CallbackQuery):
    await _show_links(c, int(c.data.split(":")[1]))
    await c.answer()


@store_router.callback_query(F.data.startswith("d:"))
async def delete_link(c: CallbackQuery):
    parts = c.data.split(":")
    await db.links.delete_one({"_id": parts[1]})
    await _show_links(c, int(parts[2]) if len(parts) > 2 else 0)
    await c.answer("Deleted ✅")
