import os

# Bump this on every update: 1.1 -> 1.2 -> 1.3 ...
VERSION = "1.4"

# ---------- REQUIRED (Render > Environment) ----------
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
# Comma separated admin Telegram IDs, e.g. "12345,67890"
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x]

# MongoDB (Atlas free cluster). Example: mongodb+srv://user:pass@cluster0.xxxx.mongodb.net/
MONGO_URI = os.getenv("MONGO_URI", "")
DB_NAME = os.getenv("DB_NAME", "monetag_bot")

MAX_BATCH = int(os.getenv("MAX_BATCH", "5000"))   # max messages in one /batch range

# ---------- AUTO ----------
PORT = int(os.getenv("PORT", "10000"))
# Render automatically sets RENDER_EXTERNAL_URL. Or set WEBAPP_URL yourself.
WEBAPP_URL = os.getenv("WEBAPP_URL") or os.getenv("RENDER_EXTERNAL_URL", "")

# ---------- DEFAULTS (later change from the /admin panel) ----------
DEFAULTS = {
    "verify_enabled": "1",     # file gate: ad verification before sending files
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
    "verify_minutes": "30",    # after one ad, file access stays unlocked this long
    "verify_tag": "",          # Monetag verification meta tag (if asked)
    "welcome": "👋 Welcome <b>{name}</b>!\n\nOpen a file link to get your files.",
}
