"""构建当前平台的懒人包：python packaging/build.py"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

GUIDE = """i茅台懒人包 · 使用说明
========================

1. 双击运行 imaotai-console（Windows 为 imaotai-console.exe）
   浏览器会自动打开 http://127.0.0.1:8765
2. 在「账号」里添加手机号，发送验证码并登录
3. 在「设置」里填写省份/城市/经纬度，保存
4. 点「检查」验证 Token，再点「预约试跑」（无任何写操作）确认流程
5. 在「设置 → 定时任务」打开内置定时并保存，保持控制台运行即可到点自动执行
   （Windows 可同时勾选「开机自启控制台」）

命令行模式（可选）：
  imaotai-console --mode check
  imaotai-console --mode all
  imaotai-console --mode query
  imaotai-console --mode all --dry-run   # 试跑：跳过全部写操作与推送

定时运行（二选一，避免双调度重复提交）：
  A. 控制台内置定时（推荐）：保持控制台常驻
  B. 系统计划任务：08:55 执行 --mode all，18:10 执行 --mode query
     Linux/macOS crontab 示例：
       55 8 * * * /path/to/imaotai-console --mode all
  若使用 B，请在「设置 → 定时任务」关闭内置定时。

配置与日志都在本目录：
  config.json   账号配置（自动生成，请勿外发）
  .env          运行参数与推送
  .cache/scheduler_state.json  定时执行记录

注意：
  * 请直连网络，不要挂境外代理（会被 i茅台 WAF 拦截）
  * 首次运行如被系统拦截，请允许运行（PyInstaller 打包常见误报）
"""


def platform_slug() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = "arm64" if machine in {"arm64", "aarch64"} else "x64"
    if system == "windows":
        return f"windows-{arch}"
    if system == "darwin":
        return f"macos-{arch}"
    return f"linux-{arch}"


def build() -> Path:
    slug = platform_slug()
    build_dir = ROOT / "build" / "pyinstaller"
    dist_dir = ROOT / "dist"
    if build_dir.exists():
        shutil.rmtree(build_dir)
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "imaotai-console",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_dir),
        "--specpath",
        str(build_dir),
        "--collect-all",
        "curl_cffi",
        "--collect-all",
        "uvicorn",
        "--collect-all",
        "fastapi",
        "--collect-all",
        "starlette",
        "--collect-submodules",
        "imaotai",
        "--collect-submodules",
        "webui",
        "--add-data",
        f"{ROOT / 'webui' / 'static'}{os.pathsep}webui/static",
        str(ROOT / "packaging" / "launcher.py"),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)

    app_dir = dist_dir / "imaotai-console"
    package_dir = dist_dir / f"imaotai-lazy-{slug}"
    if package_dir.exists():
        shutil.rmtree(package_dir)
    shutil.copytree(app_dir, package_dir)

    shutil.copy2(ROOT / "config.example.json", package_dir / "config.example.json")
    (package_dir / "README.txt").write_text(GUIDE, encoding="utf-8")
    if platform.system() == "Windows":
        (package_dir / "start_console.bat").write_text(
            '@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\nimaotai-console.exe\r\npause\r\n',
            encoding="utf-8",
        )
    else:
        launcher = package_dir / "start.sh"
        launcher.write_text('#!/usr/bin/env bash\ncd "$(dirname "$0")"\n./imaotai-console "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)

    zip_path = dist_dir / f"imaotai-lazy-{slug}.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in package_dir.rglob("*"):
            archive.write(file, file.relative_to(package_dir))
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    checksum = Path(str(zip_path) + ".sha256")
    checksum.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    print(f"BUILT: {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"SHA256: {digest}")
    return zip_path


if __name__ == "__main__":
    build()
