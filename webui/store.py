"""配置读写：accounts -> config.json，运行参数/推送 -> .env。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from imaotai.paths import app_root

ROOT = app_root()
CONFIG_FILE = ROOT / "config.json"
ENV_FILE = ROOT / ".env"

ENV_KEYS = (
    "IMAOTAI_RESERVE_TIME",
    "IMAOTAI_RESERVE_WINDOW_MINUTES",
    "IMAOTAI_PRODUCT_IDS",
    "IMAOTAI_PROVINCE",
    "IMAOTAI_CITY",
    "IMAOTAI_LAT",
    "IMAOTAI_LNG",
    "IMAOTAI_SHOP_MODE",
    "IMAOTAI_ENABLE_REWARDS",
    "IMAOTAI_ENABLE_TRAVEL",
    "IMAOTAI_MT_VERSION",
    "IMAOTAI_PROXY",
    "IMAOTAI_AMAP_KEY",
    "SCKEY",
    "PUSH_PLUS_TOKEN",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "BARK_URL",
    "WEBHOOK_URL",
)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_config() -> dict[str, Any]:
    data = _read_json(CONFIG_FILE)
    if "accounts" not in data:
        data["accounts"] = []
    return data


def save_config(data: dict[str, Any]) -> None:
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)


def list_accounts() -> list[dict[str, Any]]:
    accounts = load_config().get("accounts") or []
    return [item for item in accounts if isinstance(item, dict)]


def upsert_account(account: dict[str, Any]) -> None:
    data = load_config()
    accounts = [item for item in data.get("accounts") or [] if isinstance(item, dict)]
    mobile = str(account.get("mobile") or "").strip()
    if not mobile:
        raise ValueError("mobile 不能为空")
    replaced = False
    for index, item in enumerate(accounts):
        if str(item.get("mobile") or "").strip() == mobile:
            merged = dict(item)
            for key, value in account.items():
                # 空值不覆盖已有凭证，避免“编辑资料”时把 token/cookie 清空
                if (value is None or value == "") and merged.get(key):
                    continue
                merged[key] = value
            accounts[index] = merged
            replaced = True
            break
    if not replaced:
        accounts.append(account)
    data["accounts"] = accounts
    save_config(data)


def delete_account(mobile: str) -> bool:
    data = load_config()
    accounts = [item for item in data.get("accounts") or [] if isinstance(item, dict)]
    remaining = [item for item in accounts if str(item.get("mobile") or "").strip() != mobile]
    if len(remaining) == len(accounts):
        return False
    data["accounts"] = remaining
    save_config(data)
    return True


def read_env() -> dict[str, str]:
    result: dict[str, str] = {}
    if not ENV_FILE.exists():
        return result
    for line in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def write_env(values: dict[str, str]) -> None:
    current = read_env()
    for key, value in values.items():
        if key not in ENV_KEYS:
            continue
        if value is None or str(value).strip() == "":
            current.pop(key, None)
        else:
            current[key] = str(value).strip()
    lines = ["# 由 i茅台 Web 控制台生成，请勿提交到 Git"]
    for key in ENV_KEYS:
        if key in current:
            lines.append(f"{key}={current[key]}")
    for key, value in current.items():
        if key not in ENV_KEYS:
            lines.append(f"{key}={value}")
    tmp = ENV_FILE.with_suffix(".env.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, ENV_FILE)


def env_defaults() -> dict[str, str]:
    values = read_env()
    return {key: values.get(key, "") for key in ENV_KEYS}
