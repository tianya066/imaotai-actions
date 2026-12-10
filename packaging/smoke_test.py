"""当前平台懒人包冒烟测试：CLI 与网页启动的任务都必须真正到达业务入口。

回归背景：v1.0.4 及以前，冻结包内 webui 以 `exe -m imaotai` 启动任务，
argparse 直接报 unrecognized arguments，但首页返回 200 掩盖了这一点。
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from contextlib import suppress
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def find_package() -> Path:
    zips = sorted((ROOT / "dist").glob("imaotai-lazy-*.zip"))
    if not zips:
        raise SystemExit("dist/ 下没有产物 zip，请先运行 python packaging/build.py")
    return zips[-1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def clean_env() -> dict[str, str]:
    prefixes = ("IMAOTAI_", "KEN_", "SCKEY", "SERVERCHAN_", "PUSH_PLUS", "TELEGRAM_", "BARK_", "WEBHOOK_")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(prefixes)}
    env.update({"PYTHONIOENCODING": "utf-8", "NO_PROXY": "127.0.0.1"})
    return env


def main() -> int:
    # CI 控制台可能是 cp1252 等非 UTF-8 代码页，强制 UTF-8 输出，避免中文断言信息崩溃
    with suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    pkg = find_package()
    print(f"SMOKE TARGET: {pkg.name}")
    with tempfile.TemporaryDirectory(prefix="imaotai-smoke-") as td:
        root = Path(td)
        with zipfile.ZipFile(pkg) as archive:
            names = set(archive.namelist())
            if names & {"config.json", ".env"}:
                print("FAIL: 产物包含真实配置文件")
                return 1
            archive.extractall(root)
        exe = root / ("imaotai-console.exe" if os.name == "nt" else "imaotai-console")
        if not exe.exists():
            print(f"FAIL: 产物缺少可执行文件 {exe.name}")
            return 1
        # zipfile.extractall 不保留可执行位，非 Windows 需手动补 +x
        if os.name != "nt":
            for script in (exe, root / "start.sh"):
                if script.exists():
                    script.chmod(0o755)
        env = clean_env()

        # 1) CLI 入口：无账号应返回业务提示（退出码 2），而不是参数错误
        cli = subprocess.run(
            [str(exe), "--mode", "check"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=180,
        )
        cli_out = (cli.stdout or "") + (cli.stderr or "")
        if "unrecognized arguments" in cli_out:
            print("FAIL: CLI 参数解析失败")
            print(cli_out.strip()[-400:])
            return 1
        print(f"OK: CLI 入口可用（exit {cli.returncode}）")

        # 2) 网页启动任务：必须到达业务入口
        port = free_port()
        proc = subprocess.Popen(
            [str(exe), "--no-browser", "--port", str(port)],
            cwd=root,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{port}"

        def request(path: str, payload: dict | None = None) -> dict:
            data = json.dumps(payload).encode() if payload is not None else None
            req = urllib.request.Request(
                base + path,
                data=data,
                method="POST" if payload is not None else "GET",
                headers={"Content-Type": "application/json", "X-IMAOTAI-UI": "1"},
            )
            with urllib.request.urlopen(req, timeout=15) as response:
                return json.loads(response.read().decode("utf-8"))

        try:
            ready = False
            for _ in range(120):
                if proc.poll() is not None:
                    print("FAIL: web 进程提前退出")
                    return 1
                try:
                    request("/api/state")
                    ready = True
                    break
                except Exception:  # noqa: BLE001 - 服务尚未就绪，轮询重试
                    time.sleep(0.5)
            if not ready:
                print("FAIL: web 未在 60 秒内就绪")
                return 1

            job = request("/api/run", {"mode": "check"})
            job_id = job["job_id"]
            snap: dict = {}
            for _ in range(240):
                snap = request(f"/api/jobs/{job_id}")
                if snap.get("status") != "running":
                    break
                time.sleep(0.5)
            lines = "\n".join(snap.get("lines", []))
            if snap.get("status") == "running":
                print("FAIL: 任务未在 120 秒内结束")
                return 1
            if "unrecognized arguments" in lines:
                print("FAIL: 网页启动的任务命中参数错误（发布阻断项复发）")
                print(lines[-400:])
                return 1
            if "没有可用账号" not in lines and "账号" not in lines:
                print("FAIL: 任务未到达业务入口")
                print(lines[-400:] or "(无输出)")
                return 1
            print(f"OK: 网页任务到达业务入口（status={snap['status']}, exit={snap.get('returncode')}）")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
    print("SMOKE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
