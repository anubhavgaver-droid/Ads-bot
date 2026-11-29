"""All database stuff lives here (MongoDB via motor).

Collections:
  users    -> one doc per Telegram user (_id = user id)
  links    -> generated file links (_id = short code)
  settings -> key/value settings editable from /admin (cached in memory)
"""
import asyncio
import time

from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ReturnDocument

import config

# Shared runtime state: bot username + bot object (filled in bot.py at startup)
STATE = {"bot": "", "obj": None}

_TASKS = set()


def spawn(coro):
    """Run a coroutine in background (keeps a reference so it isn't garbage collected)."""
    t = asyncio.create_task(coro)
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    return t


class DB:
    def __init__(self):
        self.client = None
        self.users = self.links = self.settings = self.deletes = None
        self.fsub = self.fsub_req = self.admins = self.vtokens = None
        self.fsub_n = 0  # number of force-sub channels (cache for the panel)
        self.admin_ids = set(config.OWNER_IDS)  # owners + added admins (cache)
        self.cache = {}  # settings cache -> sync reads are instant

    async def init(self, uri, name):
        self.client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=15000)
        d = self.client[name]
        self.users, self.links, self.settings, self.deletes = d.users, d.links, d.settings, d.deletes
        self.fsub, self.fsub_req = d.fsub, d.fsub_req  # force-sub channels / join requests
        self.admins = d.admins  # extra admins added from the bot
        self.vtokens = d.vtokens  # shortener verification tokens
        await self.client.admin.command("ping")
        await self.links.create_index("created")
        await self.deletes.create_index("at")
        await self.fsub_req.create_index("chat")
        await self.vtokens.create_index("exp", expireAfterSeconds=0)  # tokens clean themselves up
        self.fsub_n = await self.fsub.count_documents({})
        for k, v in config.DEFAULTS.items():
            await self.settings.update_one({"_id": k}, {"$setOnInsert": {"v": str(v)}}, upsert=True)
        async for s in self.settings.find():
            self.cache[s["_id"]] = s["v"]
        async for a in self.admins.find():
            self.admin_ids.add(a["_id"])
        # upgrade old default welcome text (custom texts stay untouched)
        if self.cache.get("welcome") in config.OLD_WELCOMES:
            await self.set("welcome", config.DEFAULTS["welcome"])
        # v2.0: old on/off switch -> verification mode (monetag | shortener | off)
        if self.cache.get("verify_enabled") == "0":
            await self.set("verify_mode", "off")
            await self.set("verify_enabled", "1")
        try:
            STATE["mongo"] = (await self.client.server_info()).get("version", "?")
        except Exception:
            STATE["mongo"] = "?"

    # ---------- settings ----------
    def get(self, k):
        return self.cache.get(k, "")

    def geti(self, k, d=0):
        try:
            return int(self.get(k))
        except ValueError:
            return d

    async def set(self, k, v):
        await self.settings.update_one({"_id": k}, {"$set": {"v": str(v)}}, upsert=True)
        self.cache[k] = str(v)

    # ---------- admins ----------
    def is_admin(self, uid) -> bool:
        return uid in self.admin_ids

    async def add_admin(self, uid, by):
        await self.admins.update_one({"_id": uid}, {"$set": {"by": by, "at": int(time.time())}}, upsert=True)
        self.admin_ids.add(uid)

    async def remove_admin(self, uid) -> bool:
        """Owners (env) can never be removed."""
        if uid in config.OWNER_IDS:
            return False
        await self.admins.delete_one({"_id": uid})
        self.admin_ids.discard(uid)
        return True

    # ---------- users ----------
    async def upsert(self, u):
        """Create/update user. Returns (user_doc, is_new)."""
        name = (u.get("first_name") or "User")[:64]
        before = await self.users.find_one_and_update(
            {"_id": u["id"]},
            {"$set": {"name": name, "username": u.get("username")},
             "$setOnInsert": {"coins": 0, "ads_watched": 0, "last_ad": 0, "last_daily": 0,
                              "joined": int(time.time()), "banned": 0,
                              "verified_until": 0, "last_start": 0}},
            upsert=True, return_document=ReturnDocument.BEFORE)
        if before is None:
            return await self.users.find_one({"_id": u["id"]}), True
        return before, False

    async def all_ids(self):
        return [d["_id"] async for d in self.users.find({"banned": 0}, {"_id": 1})]

    async def stats(self):
        day = int(time.time()) - 86400
        agg = await self.users.aggregate([{"$group": {
            "_id": None, "ads": {"$sum": "$ads_watched"}, "coins": {"$sum": "$coins"}}}]).to_list(1)
        a = agg[0] if agg else {}
        return {
            "users": await self.users.count_documents({}),
            "new24": await self.users.count_documents({"joined": {"$gt": day}}),
            "banned": await self.users.count_documents({"banned": 1}),
            "links": await self.links.count_documents({}),
            "fsub": await self.fsub.count_documents({}),
            "ads": a.get("ads", 0), "coins": a.get("coins", 0),
        }


db = DB()
