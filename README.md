# File Store Bot

Telegram file store bot: gated links (genlink / batch / custom batch), force subscribe,
Monetag ad verification, auto delete, protect content, multi-admin panel. MongoDB + Render.

## Files
- bot.py          entry point (`python bot.py`), home page, About / Features
- config.py       settings + version
- db.py           MongoDB: users, links, settings, admins, fsub, deletes
- ui.py           shared helpers + admin filter
- admin.py        Settings hub, admins, stats, broadcast, ban, restart, log channel
- store_panel.py  File Store panel (DB / log channel, force sub, links, protect, auto delete)
- ads_panel.py    Ads panel (Monetag zone, verify, rewards, in-app)
- links.py        /genlink /batch /custom_batch + delivery
- linkcrypt.py    AES-256 encrypted base64 link payloads
- verify.py       verification gate: Monetag ad OR shortener (1-2 steps)
- svcycle.py      shortener cycle logic (steps, gap, 24h access, midnight reset)
- shortener.py    URL shortener API helper
- verify_panel.py Verification settings panel
- fsub.py         Force subscribe (max 10 channels, normal / request)
- web.py          web server for Render + mini app API
- webapp/index.html  mini app (verify screen + rewards)

## Render environment variables
BOT_TOKEN=
OWNER_IDS=          (comma separated, full control; the older ADMIN_IDS also works)
MONGO_URI=
LINK_SECRET=        (any long random text; keep it forever - changing it breaks old links)
DB_NAME=
MONETAG_ZONE_ID=
WEBAPP_URL=
PYTHON_VERSION=
TIMEZONE=          (optional, default Asia/Kolkata = India time; used for the midnight reset + log times)

Build: pip install -r requirements.txt     Start: python bot.py
More admins (same permissions as owners): Settings -> Admins -> Add Admin.
