"""Start a private unconfigured profile, exercise the packaged API, then stop it."""

import json
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

from backend.providers import dpapi


def smoke(root):
    exe = root / "runtime" / "python.exe"
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    version = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
    if exe.is_file():
        info = json.loads((root / "build-info.json").read_text(encoding="utf-8"))
        assert info["version"] == version
    with tempfile.TemporaryDirectory() as folder:
        cmd = [
            str(exe if exe.is_file() else sys.executable),
            "-I",
            "-B",
            str(root / "launch.py"),
            "--background",
            "--no-tray",
            "--data-dir",
            folder,
        ]
        session = Path(folder) / "session.dpapi"
        proc = subprocess.Popen(cmd, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(150):
                if session.is_file() and session.stat().st_size:
                    break
                if proc.poll() is not None:
                    raise RuntimeError("Startup failed")
                time.sleep(0.1)
            base, token = dpapi(session.read_bytes(), True).decode().split("#")
            http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def fetch(path, body=None, key=token):
                with http.open(
                    urllib.request.Request(
                        base + path,
                        data=body,
                        headers={"X-Guardian": key, "Content-Type": "application/json"},
                    ),
                    timeout=4,
                ) as response:
                    return response.read()

            def rejected(path, status, body=None, key=token):
                try:
                    fetch(path, body, key)
                except urllib.error.HTTPError as exc:
                    with exc:
                        assert exc.code == status and exc.headers["Cache-Control"] == "no-store"
                        assert json.loads(exc.read())["detail"]
                else:
                    raise AssertionError("Unexpected request accepted")

            assert (
                b"DiskGuardian" in fetch("")
                and len(fetch("app.js")) > 10000
                and b".card" in fetch("app.css")
            )
            rejected("api/overview", 403, key="missing")
            assert json.loads(fetch("api/overview"))["settings"] is None
            for path, body, status in [
                ("api/quit", b'{"extra":true}', 422),
                ("api/forget", b'{"confirm":false,"confirm":true}', 400),
                ("test.mjs", None, 404),
            ]:
                rejected(path, status, body)
            background = json.loads(fetch("api/background"))
            assert background["mode"] == "preview" and not background["alerts"]
            assert background["tray"] == "unavailable"
            rejected("api/background/check", 409, b"{}")
            schema = json.loads(fetch("api/schema"))
            assert {
                "/api/background",
                "/api/background/check",
                "/api/background/read",
                "/api/background/pause",
            } <= schema["paths"].keys()
            assert schema["info"]["version"] == version
            assert "/api/forecast" in schema["paths"]
            assert {"/api/transfers/partial/preview", "/api/transfers/partial/decide"} <= schema[
                "paths"
            ].keys()
            assert "/api/plans/queue" in schema["paths"] and "/api/transfers/inspect" in schema["paths"]
            assert {"/api/folders", "/api/folders/files"} <= schema["paths"].keys()
            assert "folder" in schema["components"]["schemas"]["Ask"]["properties"]
            assert {"/api/index", "/api/refresh", "/api/duplicates/compare"} <= schema["paths"].keys()
            assert {"/api/searches", "/api/chat/clear", "/api/provider/test"} <= schema["paths"].keys()
            assert {
                "/api/maintenance",
                "/api/maintenance/decide",
                "/api/maintenance/preview",
                "/api/maintenance/revoke",
            } <= schema["paths"].keys()
            assert json.loads(fetch("api/maintenance")) == {"rules": [], "receipts": []}
            assert json.loads(fetch("api/transfers/current")) is None
            assert (
                subprocess.run(
                    cmd, check=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW
                ).returncode
                == 0
            )
            assert json.loads(fetch("api/quit", b"{}"))["stopping"]
            assert proc.wait(10) == 0 and not session.exists()
            print("Passed static bundle, session gate, preview, single-instance and shutdown checks")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
    subprocess.run(
        [cmd[0], "-I", "-B", str(root / "scripts" / "cache_smoke.py")],
        check=True,
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    subprocess.run(
        [cmd[0], "-I", "-B", str(root / "scripts" / "transfer_smoke.py")],
        check=True,
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


if __name__ == "__main__":
    smoke(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd())
