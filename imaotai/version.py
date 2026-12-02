"""i茅台 App 版本探测。"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import requests

from .constants import DEFAULT_MT_VERSION, ITUNES_LOOKUP_URL

LOGGER = logging.getLogger("imaotai.version")
CACHE_FILE = Path(__file__).resolve().parent.parent / ".cache" / "mt_version.json"


def _read_cache() -> str:
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return str(data.get("version") or "")
    except (OSError, json.JSONDecodeError):
        return ""


def _write_cache(version: str) -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps({"version": version}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def fetch_latest_version(timeout: float = 10.0) -> str:
    """从 iTunes Lookup API 获取最新版本号（无需抓 App Store 页面）。"""
    response = requests.get(ITUNES_LOOKUP_URL, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    results = response.json().get("results") or []
    if not results:
        raise ValueError("iTunes 查询结果为空")
    version = str(results[0].get("version") or "").strip()
    if not version:
        raise ValueError("iTunes 查询结果无 version 字段")
    return version


def resolve_mt_version(configured: str = "") -> str:
    """优先级：环境变量 > 显式配置 > 远程探测 > 本地缓存 > 内置 1.9.20。"""
    env_version = os.getenv("IMAOTAI_MT_VERSION", "").strip()
    if env_version:
        LOGGER.info("使用环境变量指定版本: %s", env_version)
        return env_version
    if configured:
        LOGGER.info("使用配置文件指定版本: %s", configured)
        return configured
    try:
        version = fetch_latest_version()
        _write_cache(version)
        LOGGER.info("远程探测到最新版本: %s", version)
        return version
    except (requests.RequestException, ValueError, json.JSONDecodeError) as exc:
        cached = _read_cache()
        LOGGER.warning("远程探测版本失败（%s），使用缓存 %s", exc, cached or DEFAULT_MT_VERSION)
        return cached or DEFAULT_MT_VERSION

