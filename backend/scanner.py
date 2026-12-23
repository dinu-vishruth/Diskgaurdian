"""Bounded breadth-first enumeration. No file data streams are opened."""

from __future__ import annotations

import os
import stat
import threading
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .associations import BROWSERS, CACHE_DIRS, association
from .config import unsafe
from .monitoring import Disk

VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".wmv", ".webm", ".m4v"}
MEDIA = VIDEO | {".wav", ".flac", ".mp3", ".jpeg", ".jpg", ".png", ".heic", ".webp", ".m4a"}
ARCHIVES = {".7z", ".rar", ".zip", ".gz", ".tar"}
DEV = {
    "node_modules",
    "dist",
    "build",
    "obj",
    "target",
    ".venv",
    "venv",
    ".git",
    ".gradle",
    "__pycache__",
    ".next",
    "site-packages",
}
SYSTEM = {
    "windows",
    "program files",
    "program files (x86)",
    "programdata",
    "boot",
    "efi",
    "system volume information",
    "recovery",
    "$recycle.bin",
    "windowsapps",
    "msocache",
    "$windows.~bt",
}
MANAGED = (
    DEV
    | SYSTEM
    | {
        "appdata",
        "application data",
        "steamapps",
        "docker",
        "packages",
        "cache",
        "caches",
        "onedrive",
        "dropbox",
        "google drive",
        ".ssh",
        ".aws",
        ".config",
        ".ollama",
        "models",
        "workspace",
        "projects",
        "src",
        "repos",
        "source",
        "code",
        "games",
        "xboxgames",
        "wsl",
    }
)
# Reparse, offline, recall on open/data access, device
SKIP = 0x400 | 0x1000 | 0x40000 | 0x400000 | 0x40


def unsupported(s):
    return bool(
        getattr(s, "st_file_attributes", 0) & SKIP
        or stat.S_ISLNK(s.st_mode)
        or not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode))
    )


def check_path(root: Path, p: Path):
    rel = p.relative_to(root)
    if unsafe("\\".join(rel.parts)):
        raise ValueError("Unsafe local path")
    current = root
    s = os.lstat(current)
    if unsupported(s):
        raise ValueError("Unsupported volume")
    for part in rel.parts:
        current = current / part
        s = os.lstat(current)
        if unsupported(s):
            raise ValueError("Link, placeholder or unsupported object")
    if p.resolve(strict=True) != p:
        raise ValueError("Non-canonical path")
    return s


def classify(p: Path):
    parts = [x.casefold() for x in p.parts[:-1]]
    names = set(parts)
    ext = p.suffix.lower()
    app, _ = association(p)
    if "$recycle.bin" in names:
        cat = "Recycle Bin"
    elif "node_modules" in names:
        cat = "Node dependencies"
    elif names & {".venv", "venv", "site-packages"}:
        cat = "Python environments"
    elif names & {"pip", "pip-cache", "uv"} and names & {"cache", ".cache", "pip-cache"}:
        cat = "Python package cache"
    elif names & {"docker", "dockerdesktop"} or p.name.casefold() in {
        "docker_data.vhdx",
        "docker-desktop.vhdx",
    }:
        cat = "Docker storage"
    elif names & {".ollama", "huggingface", "models"} or ext in {".gguf", ".safetensors", ".onnx"}:
        cat = "AI models"
    elif names & CACHE_DIRS and (
        app in BROWSERS.values() or names & {"chrome", "edge", "firefox", "brave-browser"}
    ):
        cat = "Browser cache"
    elif names & CACHE_DIRS:
        cat = "Application cache"
    elif "steamapps" in names and "common" in names:
        cat = "Installed games"
    elif names & DEV:
        cat = "Build artifacts"
    elif ext in {".dmp", ".mdmp", ".hdmp"}:
        cat = "Crash dumps"
    elif ext == ".log":
        cat = "Logs"
    elif names & {"temp", "tmp"} or ext == ".tmp":
        cat = "Windows temp" if "windows" in names else "Temporary"
    elif ext in {".exe", ".msi", ".msix", ".iso"}:
        cat = "Installers"
    elif ext in VIDEO and names & {"captures", "recordings"}:
        cat = "Recordings"
    elif ext in MEDIA:
        cat = "Media"
    elif ext in ARCHIVES:
        cat = "Archives"
    elif "downloads" in names:
        cat = "Downloads"
    else:
        cat = "Other"
    return cat, app


@dataclass(frozen=True)
class Item:
    path: str
    size: int
    mtime_ns: int
    created_ns: int
    identity: str
    links: int
    category: str
    app: str
    owner: str
    attrs: int

    @classmethod
    def read(cls, p: Path, s=None):
        s = s if s is not None else os.lstat(p)
        if unsupported(s) or not stat.S_ISREG(s.st_mode):
            raise ValueError("Unsupported file")
        cat, app = classify(p)
        owner = ""
        if "users" in [part.casefold() for part in p.parts]:
            n = [part.casefold() for part in p.parts].index("users")
            if n + 2 < len(p.parts):
                owner = p.parts[n + 1]
        return cls(
            str(p),
            s.st_size,
            s.st_mtime_ns,
            getattr(s, "st_birthtime_ns", 0),
            f"{s.st_dev}:{s.st_ino}",
            s.st_nlink,
            cat,
            app,
            owner,
            getattr(s, "st_file_attributes", 0),
        )

    def json(self):
        return asdict(self) | {"mtime_ns": str(self.mtime_ns), "created_ns": str(self.created_ns)}


@dataclass
class Scan:
    items: list[Item] = field(default_factory=list)
    cursor: list = field(default_factory=list)
    enumerated: set[str] = field(default_factory=set)
    skipped: Counter = field(default_factory=Counter)
    errors: list = field(default_factory=list)
    restarted: set[str] = field(default_factory=set)
    entries: int = 0
    elapsed: float = 0

    @property
    def complete(self):
        return not self.skipped and not self.cursor

    def summary(self):
        return dict(
            entries=self.entries,
            restarted=len(self.restarted),
            elapsed=self.elapsed,
            skipped=dict(self.skipped),
            errors=self.errors,
            complete=self.complete,
            remaining=len(self.cursor),
            files=len(self.items),
            logical=sum(x.size for x in self.items),
        )


def scan(
    disk: Disk,
    limit: int,
    seconds: int,
    rate: int,
    cancel: threading.Event,
    cursor=None,
    exclude=(),
    *,
    direct: Path | None = None,
) -> Scan:
    start = time.monotonic()
    result = Scan()
    queue = deque([(str(direct.relative_to(disk.root)), 0)] if direct else cursor or [("", 0)])
    seen = set()
    folders = set()
    priority = {
        "downloads",
        "videos",
        "desktop",
        "documents",
        "pictures",
        "users",
        "captures",
        "recordings",
    }
    while queue:
        if cancel.is_set() or time.monotonic() - start >= seconds or result.entries >= limit:
            result.skipped["cancelled" if cancel.is_set() else "resource limit"] += 1
            result.cursor = list(queue)
            break
        rel, offset, *stamp = queue.popleft()
        folder = disk.root / rel
        if any(folder.is_relative_to(p) for p in exclude):
            result.skipped["private index"] += 1
            continue
        try:
            ds = check_path(disk.root, folder)
            identifier = (ds.st_dev, ds.st_ino)
            if identifier in folders:
                result.skipped["loop"] += 1
                continue
            folders.add(identifier)
            signature = [*identifier, ds.st_mtime_ns]
            if offset and stamp != signature:
                # A resume offset cannot be trusted after a rename, insertion or removal.
                offset = 0
                result.restarted.add(str(folder))
            incomplete = bool(offset)
            with os.scandir(folder) as entries:
                for i, entry in enumerate(entries):
                    if cancel.is_set() or result.entries >= limit or time.monotonic() - start >= seconds:
                        result.skipped["cancelled" if cancel.is_set() else "resource limit"] += 1
                        queue.appendleft((rel, max(offset, i), *signature))
                        result.cursor = list(queue)
                        result.elapsed = time.monotonic() - start
                        return result
                    if i < offset:
                        continue
                    result.entries += 1
                    if result.entries % min(64, max(1, rate // 8)) == 0:
                        cancel.wait(
                            max(0, min(0.25, result.entries / rate - (time.monotonic() - start)))
                        )
                    p = Path(entry.path)
                    if (
                        len(str(p)) > 1024
                        or unsafe(entry.name)
                        or any(0xD800 <= ord(c) <= 0xDFFF for c in entry.name)
                    ):
                        result.skipped["unsafe name"] += 1
                        incomplete = True
                        continue
                    try:
                        s = entry.stat(follow_symlinks=False)
                        if unsupported(s):
                            result.skipped["link, cloud or special"] += 1
                            incomplete = True
                            continue
                        if stat.S_ISDIR(s.st_mode):
                            if direct:
                                continue
                            if len(queue) < 10000 and len(p.parts) < 64:
                                enqueue = (
                                    queue.appendleft
                                    if entry.name.casefold() in priority or p == Path.home()
                                    else queue.append
                                )
                                enqueue((str(p.relative_to(disk.root)), 0))
                            else:
                                result.skipped["directory limit"] += 1
                            continue
                        # Windows DirEntry.stat can omit file ID and link count.
                        item = Item.read(p)
                        if item.links > 1:
                            result.skipped["hard-linked names"] += 1
                            incomplete = True
                            if item.identity in seen:
                                continue
                        seen.add(item.identity)
                        result.items.append(item)
                    except (ValueError, OSError):
                        incomplete = True
                        result.skipped["file inaccessible"] += 1
                        if len(result.errors) < 10:
                            result.errors.append(str(p))
            end = os.lstat(folder)
            if [end.st_dev, end.st_ino, end.st_mtime_ns] != signature:
                result.skipped["directory changed"] += 1
            elif not incomplete:
                result.enumerated.add(str(folder))
        except (OSError, ValueError):
            result.skipped["folder inaccessible"] += 1
            if len(result.errors) < 10:
                result.errors.append(str(folder))
    result.elapsed = time.monotonic() - start
    return result
