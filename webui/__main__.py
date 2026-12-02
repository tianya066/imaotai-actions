"""启动本地 Web 控制台：python -m webui"""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="i茅台本地 Web 控制台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if not args.no_browser:
        def open_later() -> None:
            time.sleep(1.2)
            webbrowser.open(f"http://{args.host}:{args.port}/")

        threading.Thread(target=open_later, daemon=True).start()

    uvicorn.run("webui.server:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
