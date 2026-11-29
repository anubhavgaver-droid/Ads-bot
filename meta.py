"""Settings metadata shared by the panels and the settings engine (pure data, no I/O)."""

# key: (icon, label, unit, quick-pick values, min, max)
TIMERS = {
    "autodel_minutes": ("⏳", "Auto Delete", "min", [0, 5, 10, 30, 60, 180, 720, 1440], 0, 10080),
    "sticker_secs": ("⏱", "Sticker Time", "sec", [1, 2, 3, 5, 8, 10, 15], 1, 15),
    "verify_minutes": ("⏳", "Unlock Time", "min", [10, 30, 60, 120, 360, 720, 1440], 1, 10080),
    "sv_gap_min": ("⏳", "Gap", "min", [5, 15, 30, 60, 120, 360, 720], 1, 1440),
    "sv_access_hours": ("🕒", "Access", "hour", [1, 6, 12, 24, 48, 72, 168], 1, 168),
    "sv_min_secs": ("⏱", "Min Time", "sec", [0, 10, 15, 20, 30, 45, 60], 0, 120),
    "cooldown": ("⏱", "Cooldown", "sec", [10, 20, 30, 60, 120, 300], 0, 3600),
    "sv_steps": ("🔢", "Steps", "step", [1, 2], 1, 2),
}
NO_CUSTOM = {"sv_steps"}  # only quick picks, no typing

NUMERIC = set(TIMERS) | {"reward", "daily_bonus"}
RANGES = {k: (v[4], v[5]) for k, v in TIMERS.items()}


def fmt_value(unit: str, v: int) -> str:
    if unit == "min":
        if v == 0:
            return "OFF"
        return f"{v // 60}h" if v >= 60 and v % 60 == 0 else f"{v}m"
    if unit == "sec":
        return f"{v}s"
    if unit == "hour":
        return f"{v}h"
    return str(v)


LABELS = {
    "zone_id": "Monetag Zone ID", "sdk_url": "Monetag SDK URL",
    "reward": "Reward per ad (coins)", "daily_bonus": "Daily bonus (coins)",
    "verify_tag": "Verification tag (HTML meta tag, or '-' to clear)",
    "welcome": "Welcome text (HTML ok, use {name})",
    "sh1": "Shortener 1", "sh2": "Shortener 2 (optional, used for step 2/2)",
    "tut_monetag": "Monetag tutorial video link", "tut_shortener": "Shortener tutorial video link",
}

HINTS = {
    "zone_id": "\n\nThe number from your Monetag dashboard, e.g. <code>12373480</code>.",
    "sh1": "\n\nSend: <code>domain API_KEY</code>  (e.g. <code>gplinks.in abc123</code>)\n"
           "or a full API URL containing <code>{url}</code>.\nSend <code>-</code> to remove.",
    "sh2": "\n\nSame format as Shortener 1. Leave empty to use Shortener 1 for both steps.\n"
           "Send <code>-</code> to remove.",
    "tut_monetag": "\n\nSend the video link (https://…). Send <code>-</code> to remove.",
    "tut_shortener": "\n\nSend the video link (https://…). Send <code>-</code> to remove.",
}

CHANNELS = {"db_channel": "🗄 DB Channel", "log_channel": "📜 Log Channel"}
