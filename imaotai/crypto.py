"""请求签名、AES 加密与 JWT 解析。"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import time
from typing import Any

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from .constants import AES_IV, AES_KEY, SALT


def aes_cbc_encrypt(data: str, key: str = AES_KEY, iv: str = AES_IV) -> str:
    """AES-CBC/PKCS7 + Base64，用于 actParam。"""
    cipher = AES.new(key.encode("utf-8"), AES.MODE_CBC, iv.encode("utf-8"))
    encrypted = cipher.encrypt(pad(data.encode("utf-8"), AES.block_size))
    return base64.b64encode(encrypted).decode("utf-8")


def md5_sign(*parts: Any, timestamp: int | None = None) -> str:
    """登录接口签名：MD5(SALT + 拼接值 + 毫秒时间戳)。"""
    ts = timestamp if timestamp is not None else int(time.time() * 1000)
    raw = SALT + "".join(str(part) for part in parts) + str(ts)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def b64_url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def jwt_expiry(token: str) -> int | None:
    """不验签读取 JWT 的 exp（秒级时间戳）。"""
    try:
        payload = token.split(".")[1]
        data = json.loads(b64_url_decode(payload))
        exp = data.get("exp")
        return int(exp) if exp is not None else None
    except (IndexError, ValueError, TypeError, json.JSONDecodeError, binascii.Error):
        return None
