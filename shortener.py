"""URL shortener helper.

Works with the common  https://<domain>/api?api=<KEY>&url=<URL>  style shorteners
(GPLinks, Droplink, Shrinkme, ...). In the panel send either
    domain API_KEY            e.g.  gplinks.in abc123
or a full API URL with the {url} placeholder:
    https://short.site/api?api=KEY&format=json&url={url}
"""
import json
import logging
import re
from urllib.parse import quote, urlparse

import aiohttp

log = logging.getLogger("shortener")
_session = None

_URL_KEYS = ("shortenedUrl", "shortened_url", "short_url", "shortUrl", "short", "link", "result_url", "url")


def parse_shortener(raw: str):
    """'domain KEY' or 'https://..{url}..'  ->  API URL template with {url}, or None if invalid."""
    raw = (raw or "").strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")) and "{url}" in raw and " " not in raw:
        return raw
    parts = raw.split()
    if len(parts) != 2:
        return None
    domain = re.sub(r"^https?://", "", parts[0]).strip("/")
    if not re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}(:\d+)?", domain):
        return None
    return f"https://{domain}/api?api={quote(parts[1], safe='')}&url={{url}}"


def describe(raw: str) -> str:
    """Safe text for the panel (never shows the API key)."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        return urlparse(raw).netloc or "custom API"
    return re.sub(r"^https?://", "", raw.split()[0]).strip("/")


def _extract(text: str):
    text = (text or "").strip()
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        for k in _URL_KEYS:
            v = data.get(k)
            if isinstance(v, str) and v.startswith("http"):
                return v
        for v in data.values():
            if isinstance(v, dict):
                r = _extract(json.dumps(v))
                if r:
                    return r
        return None
    if isinstance(data, str) and data.startswith("http"):
        return data
    if text.startswith("http") and not re.search(r"\s", text):
        return text
    return None


def _sess() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession()
    return _session


async def shorten(raw: str, long_url: str):
    """Returns the short URL, or None on any failure."""
    tpl = parse_shortener(raw)
    if not tpl:
        return None
    api = tpl.replace("{url}", quote(long_url, safe=""))
    try:
        async with _sess().get(api, timeout=aiohttp.ClientTimeout(total=10)) as r:
            text = await r.text()
    except Exception as e:
        log.warning("shortener request failed: %s", e)
        return None
    res = _extract(text)
    # an API that just echoes our own t.me link would give free access -> treat as failure
    if not res or res.startswith("https://t.me/") or res == long_url:
        log.warning("shortener gave no usable link: %s", text[:200])
        return None
    return res
