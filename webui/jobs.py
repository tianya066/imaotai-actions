"""子进程任务管理与日志缓冲。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from imaotai.paths import app_root, is_frozen

ROOT = app_root()


@dataclass
class Job:
    id: str
    label: str
    argv: list[str]
    status: str = "running"
    returncode: int | None = None
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    lines: list[str] = field(default_factory=list)
    base_index: int = 0
    max_lines: int = 5000
    lock: threading.Lock = field(default_factory=threading.Lock)

    def append(self, line: str) -> None:
        with self.lock:
            self.lines.append(line.rstrip("\r\n"))
            if len(self.lines) > self.max_lines:
                drop = len(self.lines) - self.max_lines
                del self.lines[:drop]
                self.base_index += drop

    def snapshot(self, offset: int = 0) -> dict:
        """offset 是绝对行号；裁剪后旧游标会从头补发，不会静默丢日志。"""
        with self.lock:
            start = max(offset - self.base_index, 0)
            lines = self.lines[start:]
            total = self.base_index + len(self.lines)
        return {
            "id": self.id,
            "label": self.label,
            "status": self.status,
            "returncode": self.returncode,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "lines": lines,
            "total": total,
        }


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        self._active: str | None = None
        self._lock = threading.Lock()

    def _executable(self) -> str:
        return sys.executable or "python"

    def mode_argv(self, mode: str, dry_run: bool = False) -> list[str]:
        """源码运行走 `python -m imaotai`；冻结包走 `exe --mode`。"""
        if is_frozen():
            argv = [self._executable(), "--mode", mode]
        else:
            argv = [self._executable(), "-m", "imaotai", "--mode", mode]
        if dry_run:
            argv.append("--dry-run")
        return argv

    def start_mode(self, mode: str, dry_run: bool = False) -> Job:
        return self.start(f"运行 {mode}{'（试跑）' if dry_run else ''}", self.mode_argv(mode, dry_run))

    def start_github_sync(self, repo: str, accounts_json: str, variables: dict[str, str]) -> Job:
        gh = shutil.which("gh")
        if not gh:
            raise FileNotFoundError("未找到 GitHub CLI（gh），请先安装并执行 gh auth login")
        # 账号 JSON 走标准输入，避免出现在进程命令行；参数用列表传递，不经过 shell。
        commands: list[Sequence[str]] = [
            [gh, "secret", "set", "IMAOTAI_ACCOUNTS", "--repo", repo],
        ]
        for key, value in variables.items():
            if value:
                commands.append([gh, "variable", "set", key, "--repo", repo, "--body", value])
        return self.start_sequence("同步账号到 GitHub", commands, stdin_first=accounts_json)

    def start(self, label: str, argv: list[str], env_extra: dict[str, str] | None = None) -> Job:
        job = self._register(label, argv)
        thread = threading.Thread(target=self._run, args=(job, env_extra or {}), daemon=True)
        thread.start()
        return job

    def start_sequence(
        self, label: str, commands: list[Sequence[str]], stdin_first: str | None = None
    ) -> Job:
        job = self._register(label, list(commands[0]) if commands else [])
        thread = threading.Thread(target=self._run_sequence, args=(job, commands, stdin_first), daemon=True)
        thread.start()
        return job

    def _register(self, label: str, argv: list[str]) -> Job:
        with self._lock:
            if self._active:
                active = self._jobs.get(self._active)
                if active and active.status == "running":
                    raise RuntimeError(f"已有任务在运行：{active.label}")
            job = Job(id=uuid.uuid4().hex[:10], label=label, argv=argv)
            self._jobs[job.id] = job
            self._order.append(job.id)
            self._active = job.id
            if len(self._order) > 30:
                old = self._order.pop(0)
                self._jobs.pop(old, None)
        return job

    def _base_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def _run(self, job: Job, env_extra: dict[str, str]) -> None:
        env = self._base_env()
        env.update(env_extra)
        try:
            process = subprocess.Popen(
                job.argv,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
            )
            assert process.stdout is not None
            for line in process.stdout:
                job.append(line)
            job.returncode = process.wait()
            job.status = "success" if job.returncode == 0 else "failed"
        except FileNotFoundError as exc:
            job.append(f"[启动失败] {exc}")
            job.returncode = -1
            job.status = "failed"
        except Exception as exc:  # noqa: BLE001
            job.append(f"[执行异常] {type(exc).__name__}: {exc}")
            job.returncode = -1
            job.status = "failed"
        finally:
            self._finish(job)

    def _run_sequence(
        self, job: Job, commands: list[Sequence[str]], stdin_first: str | None
    ) -> None:
        env = self._base_env()
        try:
            for index, argv in enumerate(commands):
                feed_stdin = index == 0 and stdin_first is not None
                process = subprocess.Popen(
                    list(argv),
                    cwd=str(ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=env,
                    stdin=subprocess.PIPE if feed_stdin else subprocess.DEVNULL,
                )
                if feed_stdin and process.stdin is not None:
                    try:
                        process.stdin.write(stdin_first or "")
                        process.stdin.close()
                    except (BrokenPipeError, OSError):
                        pass
                assert process.stdout is not None
                for line in process.stdout:
                    job.append(line)
                returncode = process.wait()
                shown = " ".join(argv[:3])
                job.append(f"[{index + 1}/{len(commands)}] {shown} … 退出码 {returncode}")
                if returncode != 0:
                    job.returncode = returncode
                    job.status = "failed"
                    return
            job.returncode = 0
            job.status = "success"
        except FileNotFoundError as exc:
            job.append(f"[启动失败] {exc}")
            job.returncode = -1
            job.status = "failed"
        except Exception as exc:  # noqa: BLE001
            job.append(f"[执行异常] {type(exc).__name__}: {exc}")
            job.returncode = -1
            job.status = "failed"
        finally:
            self._finish(job)

    def _finish(self, job: Job) -> None:
        job.ended_at = time.time()
        with self._lock:
            if self._active == job.id:
                self._active = None

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def status_of(self, job_id: str) -> str | None:
        job = self._jobs.get(job_id)
        return job.status if job else None

    def active(self) -> dict | None:
        with self._lock:
            job = self._jobs.get(self._active) if self._active else None
        if not job:
            return None
        return job.snapshot(0)

    def recent(self, limit: int = 8) -> list[dict]:
        with self._lock:
            ids = list(reversed(self._order))[:limit]
        result = []
        for job_id in ids:
            job = self._jobs.get(job_id)
            if job:
                snap = job.snapshot(0)
                result.append(
                    {
                        key: snap[key]
                        for key in ("id", "label", "status", "returncode", "started_at", "ended_at")
                    }
                )
        return result
