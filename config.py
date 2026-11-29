import os

# Bump this on every update: 1.1 -> 1.2 -> 1.3 ...
VERSION = "2.2"

# ---------- REQUIRED (Render > Environment) ----------
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
# Owner Telegram IDs (full control, comma separated). Env OWNER_IDS (or the older ADMIN_IDS).
# More admins with the same permissions can be added from the bot: Settings -> Admins.
OWNER_IDS = [int(x) for x in (os.getenv("OWNER_IDS") or os.getenv("ADMIN_IDS", "")).replace(" ", "").split(",") if x]
ADMIN_IDS = OWNER_IDS  # backwards-compatible alias

# MongoDB (Atlas free cluster). Example: mongodb+srv://user:pass@cluster0.xxxx.mongodb.net/
MONGO_URI = os.getenv("MONGO_URI", "")
DB_NAME = os.getenv("DB_NAME", "monetag_bot")

# Secret key for encrypting link payloads. Any long random text. Falls back to BOT_TOKEN if empty.
# Keep it the same forever - changing it breaks all existing links.
LINK_SECRET = os.getenv("LINK_SECRET", "")

MAX_BATCH = int(os.getenv("MAX_BATCH", "5000"))   # max messages in one /batch range
FSUB_MAX = 10   # max force-subscribe channels (hard limit)
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")  # India time (IST): midnight reset + log times

# ---------- AUTO ----------
PORT = int(os.getenv("PORT", "10000"))
# Render automatically sets RENDER_EXTERNAL_URL. Or set WEBAPP_URL yourself.
WEBAPP_URL = os.getenv("WEBAPP_URL") or os.getenv("RENDER_EXTERNAL_URL", "")

# ---------- DEFAULTS (later change from the /admin panel) ----------
DEFAULTS = {
    "ads_enabled": "0",        # rewards/coins mini app ON/OFF (turn ON when you add games etc.)
    "inapp_enabled": "1",      # in-app interstitial ON/OFF
    "zone_id": os.getenv("MONETAG_ZONE_ID", ""),   # Monetag dashboard > your Mini App > zone ID
    "sdk_url": "//libtl.com/sdk.js",               # copy exact SDK URL from Monetag dashboard
    "reward": "5",             # coins per ad
    "cooldown": "30",          # seconds between ads per user
    "daily_bonus": "50",       # coins per day
    "db_channel": "",          # channel id where files are stored (set from /admin)
    "log_channel": "",         # channel id for #new_user / #restart logs (set from /admin)
    "restart_by": "",          # internal
    "protect_content": "0",    # 1 = users cannot forward/save delivered files
    "autodel_minutes": "0",    # delete delivered files after N minutes (0 = OFF)
    "start_sticker": "",       # sticker file_id shown on /start (set from the panel)
    "sticker_secs": "2",       # how long the start sticker stays (seconds)
    "verify_mode": "off",      # ONE active mode: monetag | shortener | off (add it from Settings)
    "sv_steps": "2",           # shortener steps: 1 or 2
    "sv_gap_min": "60",        # access (minutes) after step 1/2, before 2/2 is asked
    "sv_access_hours": "24",   # free access (hours) after the final step
    "sv_min_secs": "20",       # min seconds between getting the short link and coming back
    "sh1": "", "sh2": "",      # shortener 1 / 2 ("domain API_KEY" or full API url with {url})
    "tut_monetag": "", "tut_shortener": "",  # tutorial video links
    "verify_minutes": "30",    # after one ad, file access stays unlocked this long
    "verify_tag": "",          # Monetag verification meta tag (if asked)
    "welcome": "👋 Hello <b>{name}</b>!\n\nI'm a <b>File Store Bot</b> — I keep files safe and share them through special links.\n\nOpen a file link to get your files.",
}

# Older default welcome texts -> auto-upgraded to the new one (custom texts are never touched)
OLD_WELCOMES = [
    "👋 Welcome <b>{name}</b>!\n\nOpen the app, watch short ads and collect coins daily 🪙",
    "👋 Welcome <b>{name}</b>!\n\nOpen a file link to get your files.",
]
