"""Offline portable-install integrity check. Uses the standard library only."""

import hashlib
import json
import os
import stat
from pathlib import Path, PureWindowsPath

MANIFEST = "integrity.json"


def validate_name(name):
    parts = name.split("/")
    if any(
        part in {"", ".", ".."}
        or part.endswith((" ", "."))
        or "\\" in part
        or ":" in part
        or any(ord(c) < 32 or c in '<>"|?*' for c in part)
        or (
            os.path.isreserved(part)
            if hasattr(os.path, "isreserved")
            else PureWindowsPath(part).is_reserved()
        )
        for part in parts
    ):
        raise ValueError("Unsafe package path")
    if any(
        part.lower().endswith(
            (
                ".log",
                ".sqlite",
                ".sqlite-shm",
                ".sqlite-wal",
                ".db",
                ".dpapi",
                ".env",
                ".pyc",
                ".pth",
                ".lockfile",
            )
        )
        for part in parts
    ):
        raise ValueError("Private or generated file in package")


def regular(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Linked package entry")
    if stat.S_ISREG(info.st_mode):
        return True
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Unsupported package entry")
    return False


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inventory(root):
    result = {}
    pending = [root]
    while pending:
        for file in pending.pop().iterdir():
            name = file.relative_to(root).as_posix()
            validate_name(name)
            if not regular(file):
                pending.append(file)
            elif name != MANIFEST:
                result[name] = digest(file)
    return dict(sorted(result.items()))


def verify(root):
    if regular(root) or not regular(root / MANIFEST):
        raise ValueError("Invalid installation layout")
    expected = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    actual = inventory(root)
    if not actual or actual != expected:
        raise ValueError("Missing, unexpected or changed files")
    return len(actual)


if __name__ == "__main__":
    try:
        count = verify(Path(__file__).absolute().parents[1])
    except (OSError, ValueError):
        raise SystemExit(
            "Verification failed. Re-extract the original verified archive to a new folder."
        )
    print(f"Verified {count} files against the included SHA-256 inventory.")
