"""Build a relocatable Windows directory from the active, clean Python environment."""

import shutil
import sys
import tempfile
import zipfile
from importlib import metadata
from pathlib import Path

from scripts.smoke import smoke

ROOT = Path(__file__).resolve().parents[1]


def copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def package(target):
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
    inventory = []
    for name in packages:
        dist = metadata.distribution(name)
        inventory.append(f"{dist.name}=={dist.version}")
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
            if source.is_file():
                copy(source, runtime / "Lib" / "site-packages" / file)
    (target / "versions.txt").write_text("\n".join(inventory))
    for path in ["backend", "frontend/dist", "docs"]:
        for src in (ROOT / path).rglob("*"):
            if (
                src.is_file()
                and "__pycache__" not in src.parts
                and src.suffix in {".py", ".js", ".txt", ".css", ".sql", ".md", ".html", ".json"}
            ):
                copy(src, target / src.relative_to(ROOT))
    for src in ["launch.py", "README.md", "scripts/transfer_smoke.py", "scripts/cache_smoke.py"]:
        if (ROOT / src).exists():
            copy(ROOT / src, target / src)
    for pkg in ["react", "react-dom", "scheduler", "lucide-react", "loose-envify", "js-tokens"]:
        for license in (ROOT / "frontend" / "node_modules" / pkg).glob("LICENSE*"):
            copy(license, target / "licenses" / (pkg + ".txt"))
    (target / "DiskGuardian AI.cmd").write_text(
        '@echo off\nstart "" "%~dp0runtime\\pythonw.exe" -I -B "%~dp0launch.py"\n'
    )
    (target / "Console.cmd").write_text(
        '@echo off\n"%~dp0runtime\\python.exe" -I -B "%~dp0launch.py"\npause\n'
    )


if __name__ == "__main__":
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as folder:
        target = Path(folder) / "DiskGuardian AI"
        package(target)
        smoke(target)
        archive = out / "DiskGuardian-AI-Windows-x64.zip"
        with zipfile.ZipFile(
            archive.with_suffix(".tmp"), "w", zipfile.ZIP_DEFLATED, compresslevel=4
        ) as z:
            for file in target.rglob("*"):
                if file.is_file() and "__pycache__" not in file.parts:
                    z.write(file, file.relative_to(folder))
        archive.with_suffix(".tmp").replace(archive)
        print(archive, archive.stat().st_size, "bytes")
