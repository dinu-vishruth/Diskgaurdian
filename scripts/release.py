"""Run release checks and stage the source and Windows archives before promotion."""

import argparse
import json
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from backend.api import create_app
from backend.database import Store
from backend.service import Guardian
from scripts.distribution import ROOT, entries
from scripts.package import build
from scripts.smoke import smoke
from scripts.verify import digest, validate_name, verify

OUT = ROOT / "dist"
SOURCE = "DiskGuardian-AI-source.zip"
PORTABLE = "DiskGuardian-AI-Windows-x64.zip"


def export():
    with tempfile.TemporaryDirectory() as temp:
        db = Store(Path(temp) / "schema.sqlite")
        try:
            schema = create_app(Guardian(db, lambda: {}), "", 0).openapi()
            (ROOT / "docs" / "openapi.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
        finally:
            db.close()


def source(out):
    with zipfile.ZipFile(out / SOURCE, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in entries("source"):
            archive.write(path, "DiskGuardian-AI" / path.relative_to(ROOT))


def validate_archive(archive, prefix):
    seen = set()
    for item in archive.infolist():
        name = item.filename
        validate_name(name)
        if not name.startswith(prefix + "/") or name.casefold() in seen:
            raise ValueError("Invalid or duplicate archive member")
        if stat.S_ISLNK(item.external_attr >> 16) or item.external_attr & 0x400:
            raise ValueError("Unexpected archive link")
        seen.add(name.casefold())
    if not seen or archive.testzip() is not None:
        raise ValueError("Empty or corrupt archive")


def check_archives(out):
    with zipfile.ZipFile(out / SOURCE) as z:
        validate_archive(z, "DiskGuardian-AI")
        expected = {"DiskGuardian-AI/" + p.relative_to(ROOT).as_posix(): p for p in entries("source")}
        if set(z.namelist()) != set(expected) or any(
            z.read(name) != path.read_bytes() for name, path in expected.items()
        ):
            raise ValueError("Source archive changed during build")
    with zipfile.ZipFile(out / PORTABLE) as z, tempfile.TemporaryDirectory(dir=out) as folder:
        validate_archive(z, "DiskGuardian AI")
        z.extractall(folder)
        root = Path(folder) / "DiskGuardian AI"
        count = verify(root)
        for path in entries("portable"):
            if digest(path) != digest(root / path.relative_to(ROOT)):
                raise ValueError("Packaged file differs from workspace")
        subprocess.run(
            [root / "runtime/python.exe", "-I", "-B", "-S", root / "scripts/verify.py"], check=True
        )
        smoke(root)
        verify(root)
        return count


def gates():
    npm = shutil.which("npm.cmd")
    if not npm:
        raise RuntimeError("Install npm for the dashboard checks")
    for task in (["test"], ["run", "build"]):
        subprocess.run([npm, *task], cwd=ROOT / "frontend", check=True)
    subprocess.run([sys.executable, "-m", "pytest", "--tb=short"], cwd=ROOT, check=True)
    metrics = subprocess.check_output([sys.executable, "-m", "scripts.evaluate"], cwd=ROOT)
    return json.loads(metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--preview", action="store_true", help="Allow and record runtime version differences"
    )
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Release checks require Python assertions")
    OUT.mkdir(exist_ok=True)
    export()
    metrics = gates()
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        stage = Path(temp)
        info = build(stage, args.preview)
        source(stage)
        count = check_archives(stage)
        report = dict(
            **info,
            verified_files=count,
            evaluation=metrics,
            passed=[
                "frontend_tests",
                "frontend_build",
                "pytest",
                "evaluation",
                "staged_smoke",
                "archive_validation",
                "extracted_smoke",
                "installation_integrity",
            ],
        )
        (stage / "release-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        files = [SOURCE, PORTABLE, "release-report.json"]
        checks = [digest(stage / name) + "  " + name for name in files]
        (stage / "SHA256SUMS.txt").write_text("\n".join(checks) + "\n", encoding="ascii")
        for name in [*files, "SHA256SUMS.txt"]:
            (stage / name).replace(OUT / name)
        print(json.dumps(report, indent=2))
        print("\n".join(checks))


if __name__ == "__main__":
    main()
