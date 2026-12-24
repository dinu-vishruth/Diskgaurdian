from __future__ import annotations

import argparse
import logging
import logging.handlers
import msvcrt
import os
import re
import secrets
import socket
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from .api import create_app
from .database import Store
from .desktop import Tray, set_startup
from .pip_cache import default_wheels
from .providers import dpapi
from .service import Guardian


def main():
    parser = argparse.ArgumentParser(description="DiskGuardian AI for Windows")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--background", action="store_true")
    parser.add_argument("--no-tray", action="store_true")
    args = parser.parse_args()
    data = (args.data_dir or Path(os.environ["LOCALAPPDATA"]) / "DiskGuardianAI").absolute()
    data.mkdir(parents=True, exist_ok=True)
    if data.resolve() != data or data.is_junction():
        raise ValueError("Use local application data")
    web = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if not (web / "app.js").is_file():
        raise RuntimeError("Build the frontend first")
    session = data / "session.dpapi"
    with (data / "owner.lockfile").open("a+b") as instance:
        instance.seek(0)
        try:
            msvcrt.locking(instance.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            if args.background:
                return
            for _ in range(30):
                if session.exists():
                    address = dpapi(session.read_bytes(), True).decode()
                    if re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}/#[A-Za-z0-9_-]{43}", address):
                        webbrowser.open(address)
                    return
                time.sleep(0.1)
            raise RuntimeError("Already running. Try the system tray.")
        logger = logging.getLogger("diskguardian")
        logger.setLevel(logging.INFO)
        logger.addHandler(
            logging.handlers.RotatingFileHandler(
                data / "events.log", maxBytes=512000, backupCount=2, encoding="utf-8"
            )
        )
        store = Store(data / "storage.sqlite")
        tray = None
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            token = secrets.token_urlsafe(32)
            address = f"http://127.0.0.1:{port}/#{token}"

            def launch():
                webbrowser.open(address)

            s = store.settings()

            def startup(enabled):
                if args.data_dir:
                    raise ValueError("Startup is only available on the default profile")
                set_startup(enabled)

            g = Guardian(
                store,
                startup=startup,
                wheel_root=None if args.data_dir else default_wheels(),
            )

            if not args.no_tray:
                tray = Tray(launch, g, enabled=not s or s.tray)
                g.background.tray = tray
                g.notify = tray.notify

            def shutdown():
                # Stop scheduling as soon as the idle application accepts a quit request.
                g.stop.set()
                g.wake.set()
                server.should_exit = True

            app = create_app(g, token, port, web, shutdown)
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    host="127.0.0.1",
                    port=port,
                    access_log=False,
                    log_config=None,
                    proxy_headers=False,
                    ws="none",
                    limit_concurrency=32,
                )
            )

            def ready():
                while not server.started:
                    if g.stop.wait(0.1):
                        return
                session.write_bytes(dpapi(address.encode()))
                if not args.background:
                    launch()
                g.loop()

            scheduler = threading.Thread(target=ready, daemon=True)
            scheduler.start()
            try:
                server.run(sockets=[sock])
            finally:
                g.stop.set()
                g.cancel.set()
                g.wake.set()
                scheduler.join()
                if tray:
                    tray.close()
                with g.lock:
                    session.unlink(missing_ok=True)
                    store.close()


if __name__ == "__main__":
    main()
