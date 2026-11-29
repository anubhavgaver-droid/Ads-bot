"""Encrypted deep-link payloads.

A link looks like  https://t.me/<bot>?start=<payload>
<payload> = base64url( nonce(12) + AES-256-GCM(link code) )  ->  ~48 chars (Telegram allows 64)

* Nobody can decode it without the secret key (LINK_SECRET, or derived from BOT_TOKEN).
* It cannot be forged or edited: any change fails the GCM authentication tag.
* The same link code always gives the same payload (stable URL), so links never change.
* The real data (channel, message ids) stays in MongoDB; the payload only carries the code.
"""
import base64
import hashlib
import hmac

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import config
from db import STATE

_AAD = b"fsb1"
_cache = {}


def _key() -> bytes:
    if "k" not in _cache:
        secret = config.LINK_SECRET or config.BOT_TOKEN
        if not secret:
            raise RuntimeError("Set LINK_SECRET (or BOT_TOKEN) to create links")
        _cache["k"] = hashlib.sha256(b"filestore-links:" + secret.encode()).digest()
    return _cache["k"]


def encode_payload(code: str) -> str:
    raw = code.encode()
    nonce = hmac.new(_key(), b"nonce:" + raw, hashlib.sha256).digest()[:12]  # deterministic -> stable URL
    ct = AESGCM(_key()).encrypt(nonce, raw, _AAD)
    return base64.urlsafe_b64encode(nonce + ct).decode().rstrip("=")


def decode_payload(payload: str):
    """Returns the link code, or None if the payload is invalid / tampered."""
    try:
        raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        return AESGCM(_key()).decrypt(raw[:12], raw[12:], _AAD).decode()
    except Exception:
        return None


def link_url(code: str) -> str:
    return f"https://t.me/{STATE['bot']}?start={encode_payload(code)}"
