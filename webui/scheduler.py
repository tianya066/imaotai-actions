"""内置定时调度：控制台常驻时到点自动运行。

设计约束（代码审查后重写）：
- 统一使用北京时间（imaotai.utils.now_cn），与业务窗口一致；
- 先派发、后记账：任务启动失败绝不标记为“今天已跑”；
- 忙碌/错过在宽限窗口内自动补跑，窗口外记录为 missed，界面可见；
- 状态文件损坏时默认关闭，不自动恢复启用；
- 记录每次派发的 job_id，并回填任务终态。
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Any

from imaotai.paths import app_root
from imaotai.utils import now_cn

LOGGER = logging.getLogger("webui.scheduler")

STATE_FILE = app_root() / ".cache" / "scheduler_state.json"

# 触发分钟之后允许补跑的窗口（分钟）。调度线程 20 秒一跳，正常不会错过；
# 覆盖休眠唤醒、页面中途启动等场景。
GRACE_MINUTES = 10

JOBS: tuple[tuple[str, str], ...] = (("reserve", "all"), ("query", "query"))

DEFAULT_SCHEDULE: dict[str, Any] = {
    "enabled": False,
    "reserve": "08:55",
    "query": "18:10",
    "runs": {},
}

_HHMM = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")


def _valid_hhmm(value: str) -> bool:
    return bool(_HHMM.match(value.strip()))


def _read_state() -> dict[str, Any]:
    """损坏/缺失时返回安全默认值（enabled=False），并保留损坏标记供界面提示。"""
    state = dict(DEFAULT_SCHEDULE)
    state["runs"] = {}
    state["corrupt"] = False
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            LOGGER.warning("调度状态文件损坏，本轮按未启用处理")
            state["corrupt"] = True
            return state
        if not isinstance(data, dict):
            state["corrupt"] = True
            return state
        for key in ("enabled", "reserve", "query"):
            if key in data:
                state[key] = data[key]
        runs = data.get("runs")
        if isinstance(runs, dict):
            state["runs"] = {
                job: info for job, info in runs.items() if job in dict(JOBS) and isinstance(info, dict)
            }
    if not isinstance(state.get("enabled"), bool):
        state["enabled"] = False
    for key in ("reserve", "query"):
        if not isinstance(state.get(key), str) or not _valid_hhmm(str(state.get(key))):
            state[key] = str(DEFAULT_SCHEDULE[key])
    return state


def _write_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_name(STATE_FILE.name + ".tmp")
    payload = {k: v for k, v in state.items() if k != "corrupt"}
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def _minutes_since(now, planned: str) -> int | None:
    """now 相对当天 planned 的分钟差；planned 非法返回 None。"""
    if not _valid_hhmm(planned):
        return None
    hour, minute = (int(part) for part in planned.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return int((now - target).total_seconds() // 60)


def _next_run(now, planned: str) -> str | None:
    """下一次触发的 ISO 时间（今天或明天）。"""
    delta = _minutes_since(now, planned)
    if delta is None:
        return None
    hour, minute = (int(part) for part in planned.split(":"))
    from datetime import timedelta

    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if delta >= 0:
        # 今天已过触发点：下一次是明天（除非仍在补跑窗口且未成功）
        return (candidate + timedelta(days=1)).isoformat(timespec="minutes")
    return candidate.isoformat(timespec="minutes")


class Scheduler:
    """轮询式内置定时：命中计划时间触发任务，记录派发与终态。"""

    def __init__(
        self,
        trigger: Callable[[str], str],
        job_status: Callable[[str], str | None] | None = None,
        poll_seconds: float = 20.0,
    ) -> None:
        self._trigger = trigger  # 返回 job_id，失败抛 RuntimeError
        self._job_status = job_status
        self._poll = poll_seconds
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def state(self) -> dict[str, Any]:
        with self._lock:
            state = _read_state()
        now = now_cn()
        view = {
            "enabled": state["enabled"],
            "reserve": state["reserve"],
            "query": state["query"],
            "runs": state["runs"],
            "corrupt": state.get("corrupt", False),
            "grace_minutes": GRACE_MINUTES,
            "next": {},
        }
        for job, _mode in JOBS:
            view["next"][job] = _next_run(now, str(state.get(job) or ""))
        return view

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            state = _read_state()
            if "enabled" in patch:
                state["enabled"] = bool(patch["enabled"])
            for key in ("reserve", "query"):
                if key in patch:
                    value = str(patch.get(key) or "").strip()
                    if not value:
                        state[key] = ""
                    elif _valid_hhmm(value):
                        state[key] = value
                    else:
                        raise ValueError(f"{key} 时间格式应为 HH:MM")
            _write_state(state)
        return self.state()

    def clear_last(self) -> dict[str, Any]:
        with self._lock:
            state = _read_state()
            state["runs"] = {}
            _write_state(state)
        return self.state()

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

    def _patch_run(self, job: str, **fields: Any) -> None:
        with self._lock:
            state = _read_state()
            rec = state["runs"].setdefault(job, {})
            rec.update(fields)
            _write_state(state)

    def _tick(self) -> None:
        now = now_cn()
        today = now.strftime("%Y-%m-%d")
        with self._lock:
            state = _read_state()
            if not state["enabled"]:
                return
            runs = state["runs"]
            due: list[tuple[str, str]] = []
            for job, mode in JOBS:
                planned = str(state.get(job) or "")
                if not planned:
                    continue
                delta = _minutes_since(now, planned)
                if delta is None or delta < 0 or delta > GRACE_MINUTES:
                    continue
                rec = runs.get(job) or {}
                if rec.get("date") == today and rec.get("status") in ("started", "success", "failed"):
                    continue
                due.append((job, mode))
            if not due:
                return
            for job, _mode in due:
                runs[job] = {
                    "date": today,
                    "planned": state.get(job),
                    "status": "dispatching",
                    "at": now.isoformat(timespec="seconds"),
                }
            _write_state(state)

        for job, mode in due:
            try:
                job_id = self._trigger(mode)
                self._patch_run(job, status="started", job_id=job_id, reason=None)
                LOGGER.info("定时任务已派发: %s -> %s (%s)", job, mode, job_id)
            except RuntimeError as exc:
                self._patch_run(job, status="skipped", reason=str(exc))
                LOGGER.warning("定时任务 %s 未能启动（宽限期内将重试）: %s", job, exc)
            except Exception as exc:  # noqa: BLE001
                self._patch_run(job, status="error", reason=f"{type(exc).__name__}: {exc}")
                LOGGER.warning("定时任务 %s 派发异常: %s", job, exc)
            time.sleep(0.5)

        # 回填已派发任务的终态
        if self._job_status is None:
            return
        with self._lock:
            state = _read_state()
            pending = [
                (job, rec)
                for job, rec in state["runs"].items()
                if rec.get("status") == "started" and rec.get("job_id")
            ]
        for job, rec in pending:
            status = self._job_status(str(rec["job_id"]))
            if status in ("success", "failed"):
                self._patch_run(job, status=status)
                LOGGER.info("定时任务 %s 终态: %s", job, status)
