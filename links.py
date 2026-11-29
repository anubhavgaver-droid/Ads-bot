"""File-store link logic: /genlink, /batch, /custom_batch + delivery of files.

Link types (stored in db.links):
  single  -> 1 message copied into the DB channel
  custom  -> several messages copied into the DB channel (list of ids)
  batch   -> a range first..last of messages that already live in a channel
             where the bot is admin (nothing is copied, files stay in that channel)
Deep link format:  https://t.me/<bot>?start=<AES-256 encrypted base64 payload> (see linkcrypt.py)
"""
import asyncio
import html
import logging
import re
import secrets
import time
from urllib.parse import quote

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

import config
from db import STATE, db
from linkcrypt import decode_payload, link_url
from ui import admin_filter

log = logging.getLogger("links")

links_router = Router()
links_router.message.filter(admin_filter)

MEDIA = {"document", "video", "photo", "audio", "voice", "animation", "video_note"}


# ======================= helpers =======================
def not_cmd(m: Message) -> bool:
    """True for anything that is not a /command (files, text, links ...)."""
    return not (m.text and m.text.startswith("/"))


async def create_link(kind, chat, ids=None, first=None, last=None) -> str:
    code = secrets.token_urlsafe(6)
    doc = {"_id": code, "kind": kind, "chat": chat, "created": int(time.time()), "views": 0}
    if ids is not None:
        doc["ids"] = ids
    else:
        doc["first"], doc["last"] = first, last
    await db.links.insert_one(doc)
    return code


async def send_link(m: Message, code: str, count: int, title: str):
    url = link_url(code)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="🔗 Share Link", url="https://t.me/share/url?url=" + quote(url))]])
    await m.answer(f"✅ <b>{title}</b> created · {count} file(s)\n\n<code>{url}</code>", reply_markup=kb)


async def store(m: Message) -> int:
    """Copy any message (file, text, link ...) into the DB channel, return its message id."""
    ch = db.geti("db_channel")
    if not ch:
        raise RuntimeError("DB channel not set")
    r = await m.copy_to(ch)
    return r.message_id


async def bot_is_admin(bot: Bot, chat_id: int) -> bool:
    try:
        me = await bot.get_chat_member(chat_id, bot.id)
        return me.status in ("administrator", "creator")
    except Exception:
        return False


async def parse_ref(m: Message, bot: Bot):
    """Read (chat_id, message_id) from a forwarded channel post or a t.me message link."""
    o = m.forward_origin
    if o is not None and getattr(o, "type", None) == "channel":
        return o.chat.id, o.message_id
    t = (m.text or "").strip()
    mt = re.search(r"t\.me/c/(\d+)/(\d+)", t)
    if mt:
        return int("-100" + mt.group(1)), int(mt.group(2))
    mt = re.search(r"t\.me/([A-Za-z0-9_]{4,})/(\d+)", t)
    if mt:
        try:
            ch = await bot.get_chat("@" + mt.group(1))
            return ch.id, int(mt.group(2))
        except Exception:
            return None
    return None


# ======================= delivery (used by bot.py / web.py) =======================
async def exists(payload: str) -> bool:
    code = decode_payload(payload)
    return bool(code) and await db.links.count_documents({"_id": code}, limit=1) > 0


CANCELS = {}  # token -> (user id, asyncio.Event)


async def _copy(bot: Bot, uid: int, chat, mid: int, protect: bool):
    """Copy one message to the user. Returns the new message id, or None if skipped."""
    for _ in range(3):
        try:
            r = await bot.copy_message(uid, chat, mid, protect_content=protect)
            return r.message_id
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            raise
        except TelegramBadRequest:
            return None  # deleted / not accessible -> skip
        except Exception:
            return None
    return None


async def schedule_delete(uid: int, ids: list):
    mins = db.geti("autodel_minutes", 0)
    if mins <= 0 or not ids:
        return
    at = int(time.time()) + mins * 60
    await db.deletes.insert_many(
        [{"chat": uid, "ids": ids[i:i + 100], "at": at} for i in range(0, len(ids), 100)])


async def autodelete_loop(bot: Bot):
    """Background worker: deletes delivered files when their time is up (survives restarts)."""
    while True:
        await asyncio.sleep(15)
        try:
            now = int(time.time())
            async for d in db.deletes.find({"at": {"$lte": now}}).limit(50):
                try:
                    await bot.delete_messages(d["chat"], d["ids"])
                except Exception:
                    pass
                await db.deletes.delete_one({"_id": d["_id"]})
        except Exception as e:
            log.warning("autodelete: %s", e)


async def deliver(bot: Bot, uid: int, payload: str) -> int:
    """Send all files of a link to the user (with Cancel button). Returns how many were sent."""
    code = decode_payload(payload)
    if not code:
        return 0
    d = await db.links.find_one_and_update({"_id": code}, {"$inc": {"views": 1}})
    if not d:
        return 0
    ids = list(d["ids"]) if "ids" in d else range(d["first"], d["last"] + 1)
    total = len(ids)

    tok = secrets.token_hex(4)
    ev = asyncio.Event()
    CANCELS[tok] = (uid, ev)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Cancel", callback_data=f"x:{tok}")]])
    wait = None
    try:
        wait = await bot.send_message(uid, "⏳ <b>Please wait…</b>\nYour files are being delivered.", reply_markup=kb)
    except TelegramForbiddenError:
        CANCELS.pop(tok, None)
        return 0
    except Exception:
        pass

    protect = db.get("protect_content") == "1"
    sent_ids = []
    last_edit = time.monotonic()
    try:
        for i, mid in enumerate(ids, 1):
            if ev.is_set():
                break
            try:
                new_id = await _copy(bot, uid, d["chat"], mid, protect)
                if new_id:
                    sent_ids.append(new_id)
            except TelegramForbiddenError:
                break  # user blocked the bot
            if wait and total > 10 and time.monotonic() - last_edit > 3:
                last_edit = time.monotonic()
                try:
                    await bot.edit_message_text(
                        f"⏳ <b>Please wait…</b>\nSending {i}/{total}",
                        chat_id=uid, message_id=wait.message_id, reply_markup=kb)
                except Exception:
                    pass
            await asyncio.sleep(0.04)
    finally:
        CANCELS.pop(tok, None)

    cancelled = ev.is_set()
    if wait:
        try:
            if cancelled:
                await bot.edit_message_text(f"⏹ <b>Delivery cancelled</b> · {len(sent_ids)} file(s) sent.",
                                            chat_id=uid, message_id=wait.message_id)
            else:
                await bot.delete_message(uid, wait.message_id)
        except Exception:
            pass

    if not sent_ids and not cancelled:
        try:
            await bot.send_message(uid, "⚠️ Files are unavailable right now (removed or bot lost access).")
        except Exception:
            pass
        return 0

    mins = db.geti("autodel_minutes", 0)
    if mins > 0 and sent_ids:
        to_delete = list(sent_ids)
        try:
            note = await bot.send_message(
                uid, f"⏳ These files will be <b>deleted in {mins} min</b>. Save them elsewhere before that!")
            to_delete.append(note.message_id)
        except Exception:
            pass
        await schedule_delete(uid, to_delete)
    return len(sent_ids)


async def proceed(bot: Bot, uid: int, payload: str):
    """Ad-verification gate, then delivery (called after the force-sub check passed)."""
    row = await db.users.find_one({"_id": uid}) or {}
    if row.get("banned"):
        return
    gate_off = (db.get("verify_enabled") != "1" or not db.get("zone_id") or not config.WEBAPP_URL)
    if gate_off or row.get("verified_until", 0) > time.time():
        await deliver(bot, uid, payload)
        return
    mins = db.geti("verify_minutes", 30)
    url = config.WEBAPP_URL.rstrip("/") + "/?verify=" + payload
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Click to Verify", web_app=WebAppInfo(url=url))]])
    await bot.send_message(uid, f"🔒 Verify once to unlock your files.\n"
                                f"After verification you get free access for <b>{mins} minutes</b>.",
                           reply_markup=kb)


@links_router.callback_query(F.data.startswith("x:"))
async def cancel_delivery(c: CallbackQuery):
    item = CANCELS.get(c.data[2:])
    if item and item[0] == c.from_user.id:
        item[1].set()
        await c.answer("Cancelling…")
    else:
        await c.answer("Already finished.")


# ======================= /genlink =======================
class Gen(StatesGroup):
    wait = State()


class Batch(StatesGroup):
    first = State()
    last = State()


class CBatch(StatesGroup):
    collect = State()


CB = {}  # admin id -> {"ids": [...], "lock": asyncio.Lock()}
ALL_STATES = StateFilter(Gen.wait, Batch.first, Batch.last, CBatch.collect)


@links_router.message(Command("cancel"), ALL_STATES)
async def cancel(m: Message, state: FSMContext):
    CB.pop(m.from_user.id, None)
    await state.clear()
    await m.answer("❌ Cancelled.")


@links_router.message(Command("genlink"))
async def genlink_cmd(m: Message, state: FSMContext):
    if not db.geti("db_channel"):
        await m.answer("❌ First set a DB channel:\n/admin → 🗄 DB Channel")
        return
    await state.set_state(Gen.wait)
    await m.answer("📎 <b>Single link</b>\n\nSend the file / message (file, text, link, anything).\n"
                   "You get one link per message. /cancel to stop.")


async def _gen(m: Message):
    try:
        mid = await store(m)
    except Exception as e:
        await m.answer(f"❌ {html.escape(str(e))}\nSet the DB channel in /admin and make the bot admin there.")
        return
    code = await create_link("single", db.geti("db_channel"), ids=[mid])
    await send_link(m, code, 1, "Link")


@links_router.message(Gen.wait, not_cmd)
async def gen_got(m: Message):
    await _gen(m)


# ======================= /batch (range from a channel) =======================
@links_router.message(Command("batch"))
async def batch_cmd(m: Message, state: FSMContext):
    await state.set_state(Batch.first)
    await m.answer("📦 <b>Batch</b>\n\n1️⃣ Forward the <b>FIRST</b> message from your channel "
                   "(bot must be admin there) or send its message link.\n\n/cancel to stop.")


@links_router.message(Batch.first, not_cmd)
async def batch_first(m: Message, state: FSMContext, bot: Bot):
    ref = await parse_ref(m, bot)
    if not ref:
        await m.answer("❌ Couldn't read that. Forward a channel message or send a t.me message link.")
        return
    if not await bot_is_admin(bot, ref[0]):
        await m.answer("❌ Bot is not admin in that channel. Add it as admin and try again.")
        return
    await state.update_data(chat=ref[0], first=ref[1])
    await state.set_state(Batch.last)
    await m.answer("2️⃣ Now forward the <b>LAST</b> message (or send its link).")


@links_router.message(Batch.last, not_cmd)
async def batch_last(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    ref = await parse_ref(m, bot)
    if not ref:
        await m.answer("❌ Couldn't read that. Forward a channel message or send a t.me message link.")
        return
    if ref[0] != d["chat"]:
        await m.answer("❌ That message is from a different channel. Send one from the same channel.")
        return
    a, z = sorted((d["first"], ref[1]))
    n = z - a + 1
    if n > config.MAX_BATCH:
        await m.answer(f"❌ Too big ({n}). Max {config.MAX_BATCH} messages per batch.")
        return
    await state.clear()
    code = await create_link("batch", ref[0], first=a, last=z)
    await send_link(m, code, n, "Batch")


# ======================= /custom_batch (send files one by one) =======================
@links_router.message(Command("custom_batch"))
async def cbatch_cmd(m: Message, state: FSMContext):
    if not db.geti("db_channel"):
        await m.answer("❌ First set a DB channel:\n/admin → 🗄 DB Channel")
        return
    CB[m.from_user.id] = {"ids": [], "lock": asyncio.Lock()}
    await state.set_state(CBatch.collect)
    await m.answer("🗂 <b>Custom batch</b>\n\nSend the files one by one (any type).\n"
                   "I confirm every 10 files. When finished send /done\n/cancel to abort.")


@links_router.message(Command("done"), CBatch.collect)
async def cbatch_done(m: Message, state: FSMContext):
    s = CB.get(m.from_user.id)
    if not s:
        await state.clear()
        return
    async with s["lock"]:  # wait for files still being saved
        CB.pop(m.from_user.id, None)
        ids = list(s["ids"])
    await state.clear()
    if not ids:
        await m.answer("❌ No files were added.")
        return
    code = await create_link("custom", db.geti("db_channel"), ids=ids)
    await send_link(m, code, len(ids), "Custom Batch")


@links_router.message(CBatch.collect, not_cmd)
async def cbatch_add(m: Message):
    s = CB.get(m.from_user.id)
    if not s:
        return
    async with s["lock"]:  # keeps the original sending order
        try:
            s["ids"].append(await store(m))
        except Exception as e:
            await m.answer(f"❌ Failed: {html.escape(str(e))}")
            return
        n = len(s["ids"])
    if n == 1 or n % 10 == 0:
        await m.answer(f"✅ {n} added — send more or /done")


# ======================= auto link: admin sends a file directly =======================
@links_router.message(F.content_type.in_(MEDIA))
async def gen_auto(m: Message):
    if not db.geti("db_channel"):
        await m.answer("❌ First set a DB channel:\n/admin → 🗄 DB Channel")
        return
    await _gen(m)
