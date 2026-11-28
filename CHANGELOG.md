# Changelog

## v1.2
- Database moved from SQLite to MongoDB (Atlas) - data now survives Render redeploys
- Atomic cooldown/daily claims (no double-claim race)
- Admin panel: Files manager (list links, delete), files count in stats
- New env vars: MONGO_URI, DB_NAME (DB_PATH removed)

## v1.2
- Database moved from SQLite to MongoDB (data survives Render redeploys)
- Admin panel: Files manager (list share links, delete files)
- Atomic reward/daily claims (no double-claim race)
- Env: MONGO_URI, DB_NAME added; DB_PATH removed

## v1.1
- File gate: ad verification (Monetag) before sending files, access stays unlocked for N minutes (default 30)
- Admin: send any file to the bot to get a gated share link
- Admin panel: Unlock Time setting, version shown in panel

## v1.0
- Telegram bot + Mini App with Monetag SDK (rewarded + in-app ads)
- Render web server, admin panel with buttons, coins, daily bonus
