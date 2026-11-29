# Changelog

## v2.2 - one clean Settings panel
- Single Settings panel with 4 pages and Back / Next: 1 Verification · 2 Mini App & Rewards · 3 File Store · 4 Manage
- Verification page: nothing active -> [➕ Add Verification] -> choose Monetag Ad or Shortener; active one shows ALL its settings (zone, token/verify tag, in-app ads, timers, shortener, tutorial) + Change / Remove. Only one can be active
- Every timer has quick-pick buttons (tap the timer -> choose 5m / 10m / 1h ... or ✏️ Custom): auto delete, sticker time, unlock time, gap, access, min time, cooldown, steps
- Toggles show ✅ when ON and ❌ when OFF; Protect Content moved to the bottom of the File Store page
- Force Sub: full channel list in one screen (Normal / Request), 5 channels per page with Back / Next
- Links and Admins lists are paged too (5 per page)
- Verification default is now OFF for new installs (add it from the panel)

## v2.1
- India time (Asia/Kolkata) everywhere: shortener midnight reset and #restart log time now use IST (env TIMEZONE, default Asia/Kolkata)
- Replaces TZ_MINUTES; added tzdata to requirements

## v2.0
- Shortener verification added next to Monetag: ONE mode is active at a time (Settings -> 🔐 Verification: Monetag Ad / Shortener / OFF)
- Shortener cycle: Verify 1/2 -> free access for GAP minutes -> Verify 2/2 -> free access for 24h (hours adjustable); 1-step mode also available
- Unfinished progress (only 1/2 done) resets at midnight (TZ_MINUTES, default IST); gap time, access hours, steps and min-time are all adjustable
- Shortener 1 / Shortener 2 (domain + API key, or full API URL with {url}); 🧪 Test Shortener button; API keys are never shown in the panel
- 📺 How to Verify (Tutorial) button for both Monetag and Shortener verification (links set from the panel)
- One-time verification tokens (auto-expire) + minimum-time check against bypass; old File Verify switch migrated to the new mode

## v1.9
- Links are now encrypted base64 URLs (AES-256-GCM, linkcrypt.py) for single, batch and custom batch - nobody can decode, guess or edit them
- Normal links (?start=g_xxxx) removed - old links stop working, recreate them
- New env var LINK_SECRET (falls back to BOT_TOKEN if empty); new dependency: cryptography

## v1.8
- Start sticker: shown on every /start (direct, shared bot link or file deep link) for N seconds, then deleted, then the home page / link flow continues
- Set from Settings -> File Store -> 🎞 Start Sticker (just send any sticker, the file id is fetched automatically; "-" removes it)
- Sticker time adjustable 1-15 seconds (⏱ Sticker Time)
- Force-sub / link checks run while the sticker plays, so deep links stay fast

## v1.7
- Project renamed: File Store Bot (folder file_store_bot, zip file_store_bot_vX.Y.zip)
- Home page: ⚙️ Settings button visible only to owners/admins
- Multiple admins: owners (env OWNER_IDS / ADMIN_IDS) can add/remove admins from Settings -> Admins; admins have the same permissions as owners
- Panels separated: Settings hub -> 📁 File Store (DB/log channel, force sub, links, protect, auto delete, welcome) and 📺 Ads (Monetag zone, verify, rewards, in-app)
- Code split: admin.py (hub + shared settings engine), store_panel.py, ads_panel.py, ui.py (helpers + live admin filter)
- README added with files list and Render variables

## v1.6
- Force Subscribe (fsub.py): users must join channels before they get files; up to 10 channels (hard limit)
- Two modes per channel: Normal (must join) and Request (must send join request - bot records and checks it, approval not needed)
- Prompt with a Join/Request button per missing channel + "I have joined - Click" button (re-checks, then continues)
- Admin panel: Force Sub menu - add by forwarding a channel post/ID, switch Normal <-> Request, remove
- MongoDB: new collections fsub (channels) and fsub_req (join requests); all channels are checked in parallel (fast)
- Flow on a link: force-sub check -> ad verification -> delivery

## v1.5
- Delivery shows "Please wait..." with a Cancel button; delivery can be stopped midway (progress shown for big batches)
- Protect content ON/OFF (blocks forwarding/saving) - panel button
- Auto delete delivered files after N minutes (0 = OFF) - panel button; survives restarts (stored in MongoDB)
- New file-store home page with About (bot, version, Python, MongoDB, aiogram) and Features buttons
- Old default welcome text is upgraded automatically (custom texts untouched)

## v1.4 - File Store bot
- Code split into: bot.py (entry), config.py, db.py (all DB + variables), links.py (link commands), admin.py (panel), web.py (server)
- /genlink: single link for any message (file, text, link...), saved into the DB channel
- /batch: forward FIRST and LAST channel post (or send their links) -> one link for everything in between (bot must be admin in that channel)
- /custom_batch: send files one by one, /done -> one link
- Admin sends a file directly -> auto single link
- Admin panel: DB Channel, Log Channel, Links manager, Restart Bot button
- Log channel gets #new_user (profile details) and #restart (every deploy/restart) messages
- File verify keeps working on every link; Rewards/Coins mini app is OFF by default (toggle in panel)
- Old v1.3 file links (f_...) are not supported - recreate links with /genlink

## v1.3
- File verify and Rewards are now fully separate
- File link opens a clean "Click to Verify" screen (no coins/rewards UI), runs the ad directly
- After verify: bot PM "Verification successful" with unlock time, then the requested file is sent
- Admin panel: separate ON/OFF for File Verify and Rewards/Coins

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
