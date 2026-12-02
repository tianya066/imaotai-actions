"""配置加载：GitHub Secrets / 环境变量 / config.json / .env。"""

from __future__ import annotations

import ast
import base64
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .constants import DEFAULT_MT_VERSION, SHOP_MODES
from .models import Account
from .utils import parse_bool, split_list

LOGGER = logging.getLogger("imaotai.config")

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT_DIR / "config.json"
ENV_FILE = ROOT_DIR / ".env"


@dataclass
class Settings:
    accounts: list[Account] = field(default_factory=list)
    mt_version: str = DEFAULT_MT_VERSION
    reserve_time: str = "09:00"
    reserve_window_minutes: int = 180
    retry_times: int = 3
    retry_interval: float = 0.6
    request_interval: tuple[float, float] = (0.3, 0.9)
    enable_rewards: bool = True
    enable_travel: bool = True
    enable_special: bool = True
    query_results: bool = True
    dry_run: bool = False
    special_sessions: list[str] = field(default_factory=lambda: ["weekend", "month_end", "zodiac"])
    timeout: float = 15.0


def load_dotenv(path: Path = ENV_FILE) -> None:
    """极简 .env 读取，不覆盖已存在的环境变量。"""
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        LOGGER.warning("读取 %s 失败: %s", path, exc)
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _load_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError) as exc:
        LOGGER.warning("读取配置文件 %s 失败: %s", path, exc)
        return {}


def _parse_ken_env(raw: str) -> list[Account]:
    """兼容 ken 项目 KEN_IMAOTAI_ENV 格式。

    PHONE$USER_ID$DEVICE_ID$MT_VERSION$PRODUCT_ID_LIST$SHOP_ID^SHOP_MODE^PROVINCE^CITY$LAT$LNG$TOKEN$COOKIE
    """
    accounts: list[Account] = []
    for index, block in enumerate(raw.strip().split("&")):
        block = block.strip()
        if not block:
            continue
        parts = re.split(r"[#$]", block)
        if len(parts) < 10:
            LOGGER.warning("KEN_IMAOTAI_ENV 第 %d 段字段不足（需要 10 段），已跳过", index + 1)
            continue
        phone, user_id, device_id, mt_version, product_raw, shop_info, lat, lng, token, cookie = parts[:10]
        try:
            products = ast.literal_eval(product_raw)
            if not isinstance(products, (list, tuple)):
                raise TypeError
            products = [str(item) for item in products]
        except (TypeError, ValueError, SyntaxError):
            products = split_list(product_raw.strip("[]"))
        shop_bits = shop_info.split("^")
        shop_id = shop_bits[0] if shop_bits else "AUTO"
        shop_mode = shop_bits[1].upper() if len(shop_bits) > 1 and shop_bits[1] else "SMART"
        province = shop_bits[2] if len(shop_bits) > 2 else ""
        city = shop_bits[3] if len(shop_bits) > 3 else ""
        if shop_mode not in SHOP_MODES:
            shop_mode = "SMART"
        accounts.append(
            Account(
                mobile=phone.strip(),
                user_id=user_id.strip(),
                device_id=device_id.strip(),
                mt_version=mt_version.strip(),
                product_ids=products,
                shop_id=shop_id.strip() or "AUTO",
                shop_mode=shop_mode,
                province=province.strip(),
                city=city.strip(),
                lat=lat.strip(),
                lng=lng.strip(),
                token=token.strip(),
                cookie=cookie.strip(),
                label=f"账号{index + 1}",
            )
        )
    return accounts


def _load_accounts() -> list[Account]:
    raw_json = os.getenv("IMAOTAI_ACCOUNTS", "").strip()
    if raw_json:
        try:
            data = json.loads(raw_json)
            items = data.get("accounts") if isinstance(data, dict) else data
            if isinstance(items, list):
                return [Account.from_dict(item, index) for index, item in enumerate(items) if isinstance(item, dict)]
        except json.JSONDecodeError as exc:
            LOGGER.error("IMAOTAI_ACCOUNTS 不是合法 JSON: %s", exc)

    encoded = os.getenv("IMAOTAI_ACCOUNTS_BASE64", "").strip()
    if encoded:
        try:
            data = json.loads(base64.b64decode(encoded).decode("utf-8"))
            items = data.get("accounts") if isinstance(data, dict) else data
            if isinstance(items, list):
                return [Account.from_dict(item, index) for index, item in enumerate(items) if isinstance(item, dict)]
        except (ValueError, json.JSONDecodeError) as exc:
            LOGGER.error("IMAOTAI_ACCOUNTS_BASE64 解析失败: %s", exc)

    accounts_file = os.getenv("IMAOTAI_ACCOUNTS_FILE", "").strip()
    data = _load_json_file(Path(accounts_file)) if accounts_file else _load_json_file(CONFIG_FILE)
    items = data.get("accounts") if isinstance(data, dict) else data
    if isinstance(items, list) and items:
        return [Account.from_dict(item, index) for index, item in enumerate(items) if isinstance(item, dict)]

    ken_env = os.getenv("KEN_IMAOTAI_ENV", "").strip()
    if ken_env:
        return _parse_ken_env(ken_env)

    mobile = os.getenv("IMAOTAI_MOBILE", "").strip()
    if mobile:
        return [
            Account.from_dict(
                {
                    "mobile": mobile,
                    "user_id": os.getenv("IMAOTAI_USER_ID", ""),
                    "device_id": os.getenv("IMAOTAI_DEVICE_ID", ""),
                    "token": os.getenv("IMAOTAI_TOKEN", ""),
                    "cookie": os.getenv("IMAOTAI_COOKIE", ""),
                    "province": os.getenv("IMAOTAI_PROVINCE", ""),
                    "city": os.getenv("IMAOTAI_CITY", ""),
                    "lat": os.getenv("IMAOTAI_LAT", ""),
                    "lng": os.getenv("IMAOTAI_LNG", ""),
                    "shop_id": os.getenv("IMAOTAI_SHOP_ID", "AUTO"),
                    "shop_mode": os.getenv("IMAOTAI_SHOP_MODE", "SMART"),
                    "product_ids": os.getenv("IMAOTAI_PRODUCT_IDS", ""),
                    "label": os.getenv("IMAOTAI_LABEL", "账号1"),
                }
            )
        ]
    return []


def _parse_hhmm(value: str) -> str:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if not match:
        return "09:00"
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return "09:00"
    return f"{hour:02d}:{minute:02d}"


def load_settings() -> Settings:
    load_dotenv()
    settings = Settings()
    settings.accounts = _load_accounts()
    settings.mt_version = os.getenv("IMAOTAI_MT_VERSION", "").strip()
    settings.reserve_time = _parse_hhmm(os.getenv("IMAOTAI_RESERVE_TIME", "09:00"))
    settings.reserve_window_minutes = int(os.getenv("IMAOTAI_RESERVE_WINDOW_MINUTES", "180") or 180)
    settings.retry_times = max(0, int(os.getenv("IMAOTAI_RETRY_TIMES", "3") or 3))
    settings.retry_interval = float(os.getenv("IMAOTAI_RETRY_INTERVAL", "0.6") or 0.6)
    settings.enable_rewards = parse_bool(os.getenv("IMAOTAI_ENABLE_REWARDS"), True)
    settings.enable_travel = parse_bool(os.getenv("IMAOTAI_ENABLE_TRAVEL"), True)
    settings.enable_special = parse_bool(os.getenv("IMAOTAI_ENABLE_SPECIAL"), True)
    settings.query_results = parse_bool(os.getenv("IMAOTAI_QUERY_RESULTS"), True)
    settings.dry_run = parse_bool(os.getenv("IMAOTAI_DRY_RUN"), False)
    sessions = split_list(os.getenv("IMAOTAI_SPECIAL_SESSIONS", "weekend,month_end,zodiac"))
    settings.special_sessions = [item for item in sessions if item in {"weekend", "month_end", "zodiac"}]
    settings.timeout = float(os.getenv("IMAOTAI_TIMEOUT", "15") or 15)
    default_products = split_list(os.getenv("IMAOTAI_PRODUCT_IDS", ""))
    default_province = os.getenv("IMAOTAI_PROVINCE", "").strip()
    default_city = os.getenv("IMAOTAI_CITY", "").strip()
    default_lat = os.getenv("IMAOTAI_LAT", "").strip()
    default_lng = os.getenv("IMAOTAI_LNG", "").strip()
    default_shop_mode = os.getenv("IMAOTAI_SHOP_MODE", "").strip().upper()

    valid: list[Account] = []
    for index, account in enumerate(settings.accounts):
        missing = [key for key in ("mobile", "user_id", "device_id", "token") if not getattr(account, key)]
        if missing:
            LOGGER.warning("账号 %s 缺少字段 %s，已跳过", account.display_name, ",".join(missing))
            continue
        if account.shop_mode not in SHOP_MODES:
            account.shop_mode = "SMART"
        if not account.product_ids:
            account.product_ids = list(default_products)
        if not account.province:
            account.province = default_province
        if not account.city:
            account.city = default_city
        if not account.lat:
            account.lat = default_lat
        if not account.lng:
            account.lng = default_lng
        if default_shop_mode in SHOP_MODES and account.shop_mode == "SMART":
            account.shop_mode = default_shop_mode
        valid.append(account)
    settings.accounts = valid
    return settings
