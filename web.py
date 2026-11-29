"""Web server (Render needs a port): serves the mini app + its API."""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
from urllib.parse import parse_qsl

import aiohttp
from aiohttp import web
from pymongo import ReturnDocument

import config
from db import STATE, db, spawn
from links import deliver

log = logging.getLogger("web")
BASE = os.path.dirname(os.path.abspath(__file__))


# ======================= auth =======================
def check_init_data(init_data: str):
    """Validate Telegram WebApp initData (HMAC). Returns user dict or None."""
    try:
        data = dict(parse_qsl(init_data, strict_parsing=True))
        got = data.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        secret = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        if time.time() - int(data.get("auth_date", 0)) > 86400:
            return None
        return json.loads(data["user"])
    except Exception:
        return None


async def auth(request):
    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest()
    u = check_init_data(body.get("initData", ""))
    if not u:
        raise web.HTTPUnauthorized()
    row, _ = await db.upsert(u)
    if row.get("banned"):
        raise web.HTTPForbidden()
    return row


def me_payload(row):
    return {
        "ok": True, "bot": STATE["bot"], "name": row["name"], "coins": row["coins"],
        "ads_watched": row["ads_watched"],
        "reward": db.geti("reward", 5), "daily": db.geti("daily_bonus", 50),
        "cooldown": db.geti("cooldown", 30),
        "ads_enabled": db.get("ads_enabled") == "1" and bool(db.get("zone_id")),
    }


# ======================= pages / api =======================
async def index(request):
    with open(os.path.join(BASE, "webapp", "index.html"), encoding="utf-8") as f:
        page = f.read()
    page = (page.replace("{{ZONE_ID}}", db.get("zone_id"))
                .replace("{{SDK_URL}}", db.get("sdk_url"))
                .replace("{{VERIFY_TAG}}", db.get("verify_tag"))
                .replace("{{INAPP}}", "true" if db.get("inapp_enabled") == "1" else "false"))
    return web.Response(text=page, content_type="text/html")


async def api_me(request):
    return web.json_response(me_payload(await auth(request)))


async def api_reward(request):
    row = await auth(request)
    if db.get("ads_enabled") != "1":
        return web.json_response({"ok": False, "error": "Rewards are disabled right now."})
    now, cd = int(time.time()), db.geti("cooldown", 30)
    new = await db.users.find_one_and_update(
        {"_id": row["_id"], "last_ad": {"$lte": now - cd}},
        {"$inc": {"coins": db.geti("reward", 5), "ads_watched": 1}, "$set": {"last_ad": now}},
        return_document=ReturnDocument.AFTER)
    if not new:
        left = max(1, cd - (now - row["last_ad"]))
        return web.json_response({"ok": False, "error": f"Please wait {left}s."})
    return web.json_response(me_payload(new))


async def api_daily(request):
    row = await auth(request)
    if db.get("ads_enabled") != "1":
        return web.json_response({"ok": False, "error": "Rewards are disabled right now."})
    now = int(time.time())
    new = await db.users.find_one_and_update(
        {"_id": row["_id"], "last_daily": {"$lte": now - 86400}},
        {"$inc": {"coins": db.geti("daily_bonus", 50)}, "$set": {"last_daily": now}},
        return_document=ReturnDocument.AFTER)
    if not new:
        left = 86400 - (now - row["last_daily"])
        return web.json_response({"ok": False, "error": f"Come back in {left // 3600}h {(left % 3600) // 60}m."})
    return web.json_response(me_payload(new))


async def api_vstart(request):
    """Called right before the ad is shown (starts the minimum-watch timer)."""
    row = await auth(request)
    await db.users.update_one({"_id": row["_id"]}, {"$set": {"last_start": int(time.time())}})
    return web.json_response({"ok": True})


async def _after_verify(uid: int, payload: str, mins: int):
    bot = STATE["obj"]
    try:
        await bot.send_message(
            uid, f"✅ <b>Verification successful!</b>\n"
                 f"You can get files without ads for the next <b>{mins} minutes</b>.")
        if payload:
            await deliver(bot, uid, payload)
    except Exception as e:
        log.warning("after verify failed: %s", e)


async def api_verify(request):
    """Ad finished -> unlock files for verify_minutes, PM the user and send the files."""
    row = await auth(request)
    now = int(time.time())
    if not row.get("last_start") or now - row["last_start"] < 5:
        return web.json_response({"ok": False, "error": "Ad not completed, try again."})
    mins = db.geti("verify_minutes", 30)
    await db.users.update_one({"_id": row["_id"]},
                              {"$set": {"verified_until": now + mins * 60, "last_start": 0}})
    body = await request.json()
    spawn(_after_verify(row["_id"], str(body.get("code", "")), mins))  # background = fast response
    return web.json_response({"ok": True})


async def health(request):
    return web.Response(text="ok")


async def keepalive():
    """Pings own /health so Render free tier doesn't sleep."""
    if not config.WEBAPP_URL:
        return
    url = config.WEBAPP_URL.rstrip("/") + "/health"
    async with aiohttp.ClientSession() as s:
        while True:
            await asyncio.sleep(600)
            try:
                await s.get(url, timeout=aiohttp.ClientTimeout(total=15))
            except Exception:
                pass


def make_app() -> web.Application:
    app = web.Application()
    app.add_routes([
        web.get("/", index), web.get("/health", health),
        web.post("/api/me", api_me), web.post("/api/reward", api_reward),
        web.post("/api/daily", api_daily),
        web.post("/api/vstart", api_vstart), web.post("/api/verify", api_verify),
    ])
    return app
