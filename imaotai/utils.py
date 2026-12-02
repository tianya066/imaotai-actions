"""通用工具函数。"""

from __future__ import annotations

import functools
import random
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from datetime import time as dt_time
from typing import Any, TypeVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    CN_TZ = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:  # Windows/macOS 精简 Python 可能没有系统时区库
    CN_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")
T = TypeVar("T")


def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def day_start_ms(day: date | datetime | None = None) -> int:
    current = day or now_cn()
    if isinstance(current, datetime):
        current = current.date()
    start = datetime.combine(current, dt_time.min, tzinfo=CN_TZ)
    return int(start.timestamp() * 1000)


def fmt_time(value: datetime | None = None) -> str:
    return (value or now_cn()).strftime("%Y-%m-%d %H:%M:%S")


def mask(value: str | None, keep: int = 4) -> str:
    if not value:
        return ""
    value = str(value)
    if len(value) <= keep * 2:
        return value[0] + "*" * max(len(value) - 2, 1) + value[-1] if len(value) > 2 else "*" * len(value)
    return f"{value[:keep]}{'*' * (len(value) - keep * 2)}{value[-keep:]}"


def parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y"}


def retry(
    times: int = 2,
    delay: float = 1.0,
    backoff: float = 1.6,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """轻量重试装饰器，最后一次失败继续抛出。"""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            wait = delay
            last_error: BaseException | None = None
            for attempt in range(times + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_error = exc
                    if attempt >= times:
                        break
                    time.sleep(wait + random.uniform(0, 0.3))
                    wait *= backoff
            assert last_error is not None
            raise last_error

        return wrapper

    return decorator


def split_list(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value).replace("，", ",").split(",") if item.strip()]
