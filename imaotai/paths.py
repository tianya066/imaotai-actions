"""运行路径：兼容源码运行与 PyInstaller 冻结包。"""

from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """配置与数据目录：源码=项目根，冻结包=exe 所在目录。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """只读资源：冻结包从 _MEIPASS 读取。"""
    if is_frozen():
        base = Path(getattr(sys, "_MEIPASS", app_root()))
        return base.joinpath(*parts)
    return Path(__file__).resolve().parent.parent.joinpath(*parts)
