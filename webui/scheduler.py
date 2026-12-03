"""内置定时调度：控制台常驻时到点自动运行。"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from imaotai.paths import app_root

LOGGER = logging.getLogger("webui.scheduler")

STATE_FILE = app_root() / ".cache" / "scheduler_state.json"

DEFAULT_SCHEDULE = {
    "enabled": True,
    "reserve": "08:55",
    "query": "18:10",
    "last": {},
}


def _read_state() -> dict[str, Any]:
    data: dict[str, Any] = {}
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    state = dict(DEFAULT_SCHEDULE)
    state.update({k: v for k, v in data.items() if k in DEFAULT_SCHEDULE})
    if not isinstance(state.get("last"), dict):
        state["last"] = {}
    return state


def _write_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


class Scheduler:
    """每分钟检查一次，命中计划时间就触发任务，每天每项只跑一次。"""

    def __init__(self, trigger: Callable[[str], None], poll_seconds: float = 20.0) -> None:
        self._trigger = trigger
        self._poll = poll_seconds
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def state(self) -> dict[str, Any]:
        with self._lock:
            return _read_state()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            state = _read_state()
            if "enabled" in patch:
                state["enabled"] = bool(patch["enabled"])
            for key in ("reserve", "query"):
                value = str(patch.get(key) or "").strip()
                if value and ":" in value:
                    state[key] = value
            _write_state(state)
            return state

    def clear_last(self) -> dict[str, Any]:
        with self._lock:
            state = _read_state()
            state["last"] = {}
            _write_state(state)
            return state

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="imaotai-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as exc:  # noqa: BLE001 - 调度线程不能因单次异常退出
                LOGGER.warning("调度检查失败: %s", exc)
            self._stop.wait(self._poll)

    def _tick(self) -> None:
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        hhmm = now.strftime("%H:%M")
        with self._lock:
            state = _read_state()
            if not state.get("enabled"):
                return
            due: list[tuple[str, str]] = []
            for job, mode in (("reserve", "all"), ("query", "query")):
                planned = str(state.get(job) or "")
                if planned and planned == hhmm and state["last"].get(job) != today:
                    due.append((job, mode))
            if not due:
                return
            for job, _mode in due:
                state["last"][job] = today
            _write_state(state)
        for job, mode in due:
            self._trigger(mode)
            time.sleep(0.5)
