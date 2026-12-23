"""Export OpenAPI, source and a smoke-tested portable Windows distribution."""

import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from backend.api import create_app
from backend.database import Store
from backend.service import Guardian
from scripts.smoke import smoke

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist"


def export():
    with tempfile.TemporaryDirectory() as temp:
        db = Store(Path(temp) / "schema.sqlite")
        try:
            schema = create_app(Guardian(db, lambda: {}), "", 0).openapi()
            (ROOT / "docs" / "openapi.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
        finally:
            db.close()


def source():
    entries = [
        ROOT / name
        for name in [
            "pyproject.toml",
            "uv.lock",
            "launch.py",
            "README.md",
            ".gitignore",
            ".env.example",
            "frontend/build.mjs",
            "frontend/index.html",
            "frontend/package.json",
            "frontend/package-lock.json",
            "frontend/tsconfig.json",
        ]
    ]
    for path in ["backend", "docs", "tests", "scripts", "frontend/src", "frontend/tests"]:
        entries.extend(
            p
            for p in (ROOT / path).rglob("*")
            if p.is_file()
            and p.suffix in (".py", ".tsx", ".ts", ".css", ".md", ".sql", ".json")
            and "__pycache__" not in p.parts
        )
    with zipfile.ZipFile(OUT / "DiskGuardian-AI-source.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(entries):
            archive.write(path, "DiskGuardian-AI" / path.relative_to(ROOT))


def main():
    if not __debug__:
        raise RuntimeError("Release checks require Python assertions")
    OUT.mkdir(exist_ok=True)
    export()
    subprocess.run([sys.executable, "-m", "scripts.package"], check=True, cwd=ROOT)
    source()
    checks = []
    for name in ["DiskGuardian-AI-source.zip", "DiskGuardian-AI-Windows-x64.zip"]:
        path = OUT / name
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            assert all(
                not p.endswith((".sqlite", ".dpapi", ".env", ".pyc", ".log")) for p in z.namelist()
            )
            if "Windows" in name:
                with tempfile.TemporaryDirectory(dir=OUT) as folder:
                    z.extractall(folder)
                    root = Path(folder) / "DiskGuardian AI"
                    assert (root / "DiskGuardian AI.cmd").is_file()
                    smoke(root)
        checks.append(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + name)
    (OUT / "SHA256SUMS.txt").write_text("\n".join(checks) + "\n", encoding="ascii")
    print("\n".join(checks))


if __name__ == "__main__":
    main()
