"""Windows 开机自启：注册/移除计划任务，让控制台常驻以执行内置定时。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

TASK_NAME = "iMaoTai-Console"


def _launch_command() -> str:
    """返回用于启动控制台的命令行（冻结包用 exe，源码用 python -m webui）。"""
    root = _workdir()
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return f'cmd /c cd /d "{root}" && "{exe}" --no-browser'
    python = Path(sys.executable).resolve()
    # schtasks 不支持设置工作目录，用 cmd 先切换目录再启动
    return f'cmd /c cd /d "{root}" && "{python}" -m webui --no-browser'


def _workdir() -> str:
    from imaotai.paths import app_root

    return str(app_root())


def is_enabled() -> bool:
    result = subprocess.run(
        ["schtasks", "/Query", "/TN", TASK_NAME],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.returncode == 0


def enable() -> tuple[bool, str]:
    command = _launch_command()
    result = subprocess.run(
        [
            "schtasks",
            "/Create",
            "/TN",
            TASK_NAME,
            "/TR",
            command,
            "/SC",
            "ONLOGON",
            "/RL",
            "LIMITED",
            "/F",
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=_workdir(),
    )
    if result.returncode != 0:
        return False, (result.stderr or result.stdout or "创建计划任务失败").strip()
    return True, command


def disable() -> tuple[bool, str]:
    result = subprocess.run(
        ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        return False, (result.stderr or result.stdout or "删除计划任务失败").strip()
    return True, "已移除开机自启"
