"""懒人包入口：无参数=Web 控制台，带 --mode=命令行模式。"""

from __future__ import annotations

import argparse
import multiprocessing
import threading
import time
import webbrowser


def main() -> int:
    parser = argparse.ArgumentParser(description="i茅台懒人包")
    parser.add_argument("--mode", choices=["all", "reserve", "rewards", "travel", "special", "query", "check"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--special", choices=["weekend", "zodiac", "month_end"])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if args.mode:
        from imaotai.main import main as cli_main

        argv = ["--mode", args.mode]
        if args.dry_run:
            argv.append("--dry-run")
        if args.special:
            argv += ["--special", args.special]
        return cli_main(argv)

    import uvicorn

    if not args.no_browser:
        def open_later() -> None:
            time.sleep(1.2)
            webbrowser.open(f"http://{args.host}:{args.port}/")

        threading.Thread(target=open_later, daemon=True).start()

    from webui.server import app

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
