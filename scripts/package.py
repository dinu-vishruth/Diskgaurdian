"""Build a relocatable Windows directory from the active, clean Python environment."""

import argparse
import base64
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from importlib import metadata
from pathlib import Path

from scripts.distribution import ROOT, build_info, entries
from scripts.smoke import smoke
from scripts.verify import MANIFEST, inventory, regular, verify


def copy(src, dest):
    if not regular(src):
        raise ValueError("Expected a regular package input")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def package(target, preview=False):
    base = Path(sys.base_prefix)
    runtime = target / "runtime"
    runtime.mkdir(parents=True)
    for pattern in ["python.exe", "pythonw.exe", "python*.dll", "vcruntime*.dll", "LICENSE.txt"]:
        for file in base.glob(pattern):
            copy(file, runtime / file.name)
    for file in (base / "DLLs").iterdir():
        if file.suffix in (".pyd", ".dll") and not file.name.startswith(
            ("_test", "_tk", "tcl", "tk", "_ctypes_test")
        ):
            copy(file, runtime / "DLLs" / file.name)
    skip = {
        "test",
        "tests",
        "idlelib",
        "tkinter",
        "turtledemo",
        "__pycache__",
        "ensurepip",
        "site-packages",
        "venv",
    }
    # Keep a real Lib directory for packages that discover resource files by path.
    for file in (base / "Lib").rglob("*"):
        rel = file.relative_to(base)
        if (
            file.is_file()
            and not skip.intersection(rel.parts)
            and file.suffix in (".py", ".txt", ".pem", ".json", ".cfg", ".xml")
        ):
            copy(file, runtime / rel)
    packages = [
        "annotated-doc",
        "annotated-types",
        "anyio",
        "certifi",
        "click",
        "colorama",
        "fastapi",
        "h11",
        "httpcore",
        "httpx",
        "idna",
        "psutil",
        "pydantic",
        "pydantic-core",
        "starlette",
        "typing-extensions",
        "typing-inspection",
        "uvicorn",
    ]
    # Newer locked FastAPI builds import the OpenTelemetry API. No exporter is installed.
    if any(req.lower().startswith("opentelemetry-api") for req in metadata.requires("fastapi") or []):
        packages.append("opentelemetry-api")
    versions = []
    installed = {}
    for name in packages:
        dist = metadata.distribution(name)
        installed[name] = dist.version
        versions.append(f"{dist.name}=={dist.version}")
        for file in dist.files or []:
            if (
                ".." in file.parts
                or file.is_absolute()
                or "__pycache__" in file.parts
                or file.suffix == ".pyc"
                or file.name in ("direct_url.json", "REQUESTED")
            ):
                continue
            source = Path(dist.locate_file(file))
            dest = runtime / "Lib" / "site-packages" / file
            copy(source, dest)
            if file.hash:
                with dest.open("rb") as f:
                    checksum = hashlib.file_digest(f, file.hash.mode).digest()
                if base64.urlsafe_b64encode(checksum).rstrip(b"=").decode() != file.hash.value:
                    raise ValueError("Installed dependency record mismatch: " + name)
            elif file.name != "RECORD":
                raise ValueError("Missing dependency record hash: " + name)
    (target / "versions.txt").write_text("\n".join(versions))
    info = build_info(installed)
    info.update(python=sys.version.split()[0], preview=preview)
    if info["runtime_drift"] and not preview:
        raise ValueError(
            "Installed runtime differs from uv.lock. Use a locked environment or --preview."
        )
    (target / "build-info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    for src in entries("portable"):
        copy(src, target / src.relative_to(ROOT))
    for pkg in ["react", "react-dom", "scheduler", "lucide-react", "loose-envify", "js-tokens"]:
        for license in (ROOT / "frontend" / "node_modules" / pkg).glob("LICENSE*"):
            copy(license, target / "licenses" / (pkg + ".txt"))
    (target / "DiskGuardian AI.cmd").write_text(
        '@echo off\nstart "" "%~dp0runtime\\pythonw.exe" -I -B "%~dp0launch.py"\n'
    )
    (target / "Console.cmd").write_text(
        '@echo off\n"%~dp0runtime\\python.exe" -I -B "%~dp0launch.py"\npause\n'
    )

    (target / "Verify installation.cmd").write_text(
        '@echo off\n"%~dp0runtime\\python.exe" -I -B -S "%~dp0scripts\\verify.py"\npause\n'
    )
    (target / MANIFEST).write_text(json.dumps(inventory(target), indent=2), encoding="utf-8")
    return info


def build(out, preview=False):
    if not __debug__ or sys.platform != "win32" or sys.maxsize <= 2**32:
        raise RuntimeError("Use 64-bit Windows Python with assertions enabled")
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as folder:
        target = Path(folder) / "DiskGuardian AI"
        info = package(target, preview)
        smoke(target)
        verify(target)
        archive = out / "DiskGuardian-AI-Windows-x64.zip"
        temp = Path(folder) / "portable.tmp"
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
            for file in sorted(target.rglob("*")):
                if file.is_file():
                    z.write(file, file.relative_to(folder))
        temp.replace(archive)
        print(archive.name, archive.stat().st_size, "bytes")
        return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    build(ROOT / "dist", parser.parse_args().preview)
