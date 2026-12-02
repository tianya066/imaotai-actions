"""子进程任务管理与日志缓冲。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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
    lock: threading.Lock = field(default_factory=threading.Lock)

    def append(self, line: str) -> None:
        with self.lock:
            self.lines.append(line.rstrip("\r\n"))
            if len(self.lines) > 5000:
                del self.lines[:1000]

    def snapshot(self, offset: int = 0) -> dict:
        with self.lock:
            lines = self.lines[offset:]
            total = len(self.lines)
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

    def _python(self) -> str:
        return sys.executable or "python"

    def start_mode(self, mode: str, dry_run: bool = False) -> Job:
        argv = [self._python(), "-m", "imaotai", "--mode", mode]
        if dry_run:
            argv.append("--dry-run")
        return self.start(f"运行 {mode}{'（试跑）' if dry_run else ''}", argv)

    def start_github_sync(self, repo: str, accounts_json: str, variables: dict[str, str]) -> Job:
        gh = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
        script = (
            f'& "{gh}" secret set IMAOTAI_ACCOUNTS --repo "{repo}" --body $env:IMAOTAI_SYNC_BODY; '
            "if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; "
        )
        for key, value in variables.items():
            if value:
                script += f'& "{gh}" variable set {key} --repo "{repo}" --body "{value}"; '
        argv = ["pwsh", "-NoProfile", "-Command", script]
        return self.start("同步账号到 GitHub", argv, env_extra={"IMAOTAI_SYNC_BODY": accounts_json})

    def start(self, label: str, argv: list[str], env_extra: dict[str, str] | None = None) -> Job:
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
        thread = threading.Thread(target=self._run, args=(job, env_extra or {}), daemon=True)
        thread.start()
        return job

    def _run(self, job: Job, env_extra: dict[str, str]) -> None:
        import os

        env = os.environ.copy()
        env.update(env_extra)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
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
            job.ended_at = time.time()
            with self._lock:
                if self._active == job.id:
                    self._active = None

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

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
                result.append({key: snap[key] for key in ("id", "label", "status", "returncode", "started_at", "ended_at")})
        return result
