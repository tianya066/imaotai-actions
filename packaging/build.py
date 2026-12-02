"""构建当前平台的懒人包：python packaging/build.py"""

from __future__ import annotations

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
4. 点「检查」验证 Token，再点「完整执行」试跑

命令行模式（可选）：
  imaotai-console --mode check
  imaotai-console --mode all
  imaotai-console --mode query

定时运行：
  Windows 用「任务计划程序」添加 imaotai-console.exe --mode all，时间 08:55
  Linux/macOS 用 crontab：
    55 8 * * * /path/to/imaotai-console --mode all

配置与日志都在本目录：
  config.json   账号配置（自动生成，请勿外发）
  .env          运行参数与推送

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
    print(f"BUILT: {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.1f} MB)")
    return zip_path


if __name__ == "__main__":
    build()
