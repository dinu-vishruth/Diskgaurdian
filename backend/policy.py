import os
import re
from pathlib import Path

from .config import unsafe
from .scanner import ARCHIVES, MANAGED, MEDIA, Item


def protected(path, settings):
    p = Path(path)
    return any(p.is_relative_to(Path(x)) for x in settings.protected)


def classify(item: Item, settings, root: Path):
    p = Path(item.path)
    if not p.is_relative_to(root) or unsafe("\\".join(p.relative_to(root).parts)):
        return "C", "Outside scope or ambiguous name"
    relative = [a.casefold() for a in p.relative_to(root).parts]
    name = p.name.casefold()
    if protected(p, settings):
        return "C", "Protected in settings"
    if set(relative[:-1]) & MANAGED or any(s.startswith((".", "onedrive - ")) for s in relative):
        return "C", "System, hidden, managed or development location"
    if (
        item.links != 1
        or not item.identity.split(":")[-1].strip("0")
        or item.attrs & (0x1 | 0x2 | 0x4 | 0x200 | 0x400 | 0x800 | 0x1000 | 0x4000 | 0x40000 | 0x400000)
    ):
        return "C", "Special file attributes or multiple links"
    if re.search(
        r"password|secret|credential|private[ _-]?key|token|wallet|backup[ _-]?key|id_rsa|\.env\b", name
    ) or p.suffix.lower() in {
        ".py",
        ".ts",
        ".js",
        ".rs",
        ".go",
        ".cpp",
        ".cs",
        ".c",
        ".java",
        ".ini",
        ".yaml",
        ".yml",
        ".json",
        ".xml",
        ".key",
        ".pem",
        ".pfx",
        ".config",
        ".ps1",
        ".dll",
        ".exe",
        ".db",
    }:
        return "C", "Sensitive, application or source file"
    if p.suffix.lower() not in (ARCHIVES | MEDIA | {".pdf", ".docx", ".pptx", ".xlsx", ".msi", ".iso"}):
        return "D", "No supported file policy"
    if not set(relative[:-1]) & {
        "downloads",
        "pictures",
        "videos",
        "captures",
        "recordings",
        "documents",
        "music",
        "desktop",
        "diskguardian transfers",
    }:
        return "D", "Outside recognized personal folders"
    return "B", "Individual review required. References may break after moving."


def assert_personal(p: Path, root: Path, checked: set[Path] | None = None):
    if root.anchor and root == Path(root.anchor):
        home = Path.home().resolve()
        if (
            not p.is_relative_to(home)
            and not p.is_relative_to(root / "DiskGuardian Transfers")
            and not any(
                p.is_relative_to(root / k)
                for k in ("Videos", "Pictures", "Downloads", "Music", "Recordings", "Documents")
            )
        ):
            raise ValueError("Outside the current user's supported folders")
    for parent in p.parents:
        if parent == root:
            break
        if checked is not None and parent in checked:
            continue
        with os.scandir(parent) as listing:
            for i, entry in enumerate(listing):
                if i > 20000:
                    raise ValueError("Folder too large to certify")
                if entry.name.lower() in {
                    ".git",
                    "pyvenv.cfg",
                    "package.json",
                    "node_modules",
                    "pyproject.toml",
                    "cargo.toml",
                    "go.mod",
                    ".venv",
                    "pom.xml",
                    "setup.py",
                } or entry.name.lower().endswith((".exe", ".dll", ".sln", ".csproj")):
                    raise ValueError("Possible application or development folder")
        if checked is not None:
            checked.add(parent)
