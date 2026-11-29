"""Pure logic of the shortener verification cycle (no I/O, so it is easy to test).

Cycle with 2 steps:
  verify 1/2  ->  free access for GAP minutes
  verify 2/2  ->  free access for ACCESS hours (24h)
  access over ->  start again from 1/2
Unfinished progress (only 1/2 done) is reset at local midnight (config.TIMEZONE, default Asia/Kolkata = IST).
With 1 step: verify 1/1 -> free access for ACCESS hours.

Per-user fields:  sv_step (steps completed), sv_day (local day of the last step), sv_until (access end).
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import config


def _tz():
    """Bot time zone (default Asia/Kolkata = India time). Falls back to fixed IST +5:30."""
    try:
        return ZoneInfo(config.TIMEZONE)
    except Exception:
        return timezone(timedelta(hours=5, minutes=30))


def local_day(ts: int) -> str:
    return datetime.fromtimestamp(ts, _tz()).strftime("%Y-%m-%d")


def local_time_str() -> str:
    """Current time in the bot time zone, e.g. '29 Nov 2026, 08:30:15 PM IST'."""
    return datetime.now(_tz()).strftime("%d %b %Y, %I:%M:%S %p %Z")


def needed_step(row: dict, now: int, steps: int) -> int:
    """0 = user still has access; otherwise the step number (1..steps) to verify next."""
    if row.get("sv_until", 0) > now:
        return 0
    done = row.get("sv_step", 0)
    if done >= steps or row.get("sv_day") != local_day(now):
        done = 0  # finished cycle expired, or unfinished progress crossed midnight
    return done + 1


def apply_step(step: int, now: int, steps: int, gap_min: int, access_hours: int) -> dict:
    """Fields to save after the user completed `step`."""
    final = step >= steps
    until = now + (access_hours * 3600 if final else gap_min * 60)
    return {"sv_step": steps if final else step, "sv_day": local_day(now), "sv_until": until}
