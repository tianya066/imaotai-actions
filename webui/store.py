"""配置读写：accounts -> config.json，运行参数/推送 -> .env。

安全约束（代码审查后重写）：
- 配置文件损坏时抛 ConfigError，读写入口拒绝在损坏状态下覆盖原文件；
- 每个账号带稳定内部 id，接口对外只暴露 id，不再回传完整手机号；
- .env 值清洗换行/回车，避免注入额外键；临时文件与主文件同权限语义。
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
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

# 编辑账号时允许提交的字段；凭证类字段（token/cookie/device_id）只在新建或显式提供时写入
EDITABLE_FIELDS = (
    "label",
    "province",
    "city",
    "lat",
    "lng",
    "shop_id",
    "shop_mode",
    "product_ids",
    "mt_version",
    "mt_r",
    "mt_sn",
    "extra_headers",
)


class ConfigError(RuntimeError):
    """配置文件损坏或不可写时的显式错误。"""


def account_id(account: dict[str, Any]) -> str:
    """稳定内部 id：优先用已存储 id，否则由手机号派生（旧数据兼容）。"""
    stored = str(account.get("id") or "").strip()
    if stored:
        return stored
    mobile = str(account.get("mobile") or "")
    return hashlib.sha256(mobile.encode("utf-8")).hexdigest()[:12]


def _read_json(path: Path) -> dict[str, Any] | None:
    """返回 None 表示文件不存在；损坏时抛 ConfigError。"""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"配置文件 {path.name} 损坏或不可读：{exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件 {path.name} 顶层应为 JSON 对象")
    return data


def load_config() -> dict[str, Any]:
    data = _read_json(CONFIG_FILE)
    if data is None:
        return {"accounts": []}
    if "accounts" not in data:
        data["accounts"] = []
    if not isinstance(data["accounts"], list):
        raise ConfigError("配置文件 accounts 字段应为数组")
    return data


def save_config(data: dict[str, Any]) -> None:
    tmp = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)


def list_accounts() -> list[dict[str, Any]]:
    accounts = load_config().get("accounts") or []
    return [item for item in accounts if isinstance(item, dict)]


def find_account(accounts: list[dict[str, Any]], target: str) -> int:
    for index, item in enumerate(accounts):
        if account_id(item) == target:
            return index
    # 兼容旧数据：允许直接用手机号定位
    for index, item in enumerate(accounts):
        if str(item.get("mobile") or "").strip() == target:
            return index
    return -1


def _ensure_id(account: dict[str, Any]) -> dict[str, Any]:
    if not str(account.get("id") or "").strip():
        account["id"] = uuid.uuid4().hex[:12]
    return account


def create_account(account: dict[str, Any]) -> dict[str, Any]:
    """新建账号：补默认值并分配稳定 id。手机号重复时改为更新既有账号。"""
    mobile = str(account.get("mobile") or "").strip()
    if not mobile:
        raise ValueError("mobile 不能为空")
    data = load_config()
    accounts = [item for item in data.get("accounts") or [] if isinstance(item, dict)]
    index = find_account(accounts, mobile)
    created = dict(account)
    created["mobile"] = mobile
    if index >= 0:
        existing = accounts[index]
        merged = dict(existing)
        for key, value in created.items():
            if (value is None or value == "") and merged.get(key):
                continue
            merged[key] = value
        accounts[index] = merged
        saved = merged
    else:
        created.setdefault("label", f"账号{mobile[-4:]}")
        created.setdefault("shop_id", "AUTO")
        created.setdefault("shop_mode", "SMART")
        created.setdefault("product_ids", [])
        saved = _ensure_id(created)
        accounts.append(saved)
    data["accounts"] = accounts
    save_config(data)
    return saved


def update_account(account_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    """增量更新：只合并显式提交的字段，绝不注入新建默认值。"""
    data = load_config()
    accounts = [item for item in data.get("accounts") or [] if isinstance(item, dict)]
    index = find_account(accounts, account_id)
    if index < 0:
        raise KeyError(account_id)
    existing = dict(accounts[index])
    for key, value in changes.items():
        if key in ("id", "mobile"):
            continue  # 身份字段不可通过增量更新改动
        if value is None or value == "" or value == []:
            if key in ("product_ids",):
                existing[key] = []  # 商品列表允许显式清空
            continue  # 其余空值视为“未修改”，保留原值
        existing[key] = value
    accounts[index] = existing
    data["accounts"] = accounts
    save_config(data)
    return existing


def delete_account(account_id: str) -> bool:
    data = load_config()
    accounts = [item for item in data.get("accounts") or [] if isinstance(item, dict)]
    index = find_account(accounts, account_id)
    if index < 0:
        return False
    accounts.pop(index)
    data["accounts"] = accounts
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


def _sanitize(value: str) -> str:
    """去掉换行/回车，防止一行配置注入出第二个键值对。"""
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def write_env(values: dict[str, str]) -> None:
    current = read_env()
    for key, value in values.items():
        if key not in ENV_KEYS:
            continue
        cleaned = "" if value is None else _sanitize(value)
        if cleaned == "":
            current.pop(key, None)
        else:
            current[key] = cleaned
    lines = ["# 由 i茅台 Web 控制台生成，请勿提交到 Git"]
    for key in ENV_KEYS:
        if key in current:
            lines.append(f"{key}={current[key]}")
    for key, value in current.items():
        if key not in ENV_KEYS:
            lines.append(f"{key}={value}")
    tmp = ENV_FILE.with_name(ENV_FILE.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, ENV_FILE)


def env_defaults() -> dict[str, str]:
    values = read_env()
    return {key: values.get(key, "") for key in ENV_KEYS}
