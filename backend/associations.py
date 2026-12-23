"""Deterministic path evidence. No registry access or file content inspection."""

from pathlib import Path

BROWSERS = {
    ("google", "chrome"): "Google Chrome",
    ("microsoft", "edge"): "Microsoft Edge",
    ("bravesoftware", "brave-browser"): "Brave",
    ("mozilla", "firefox"): "Mozilla Firefox",
    ("opera software",): "Opera",
}
PRODUCTS = {
    **BROWSERS,
    ("microsoft", "vs code"): "Visual Studio Code",
    ("microsoft vs code",): "Visual Studio Code",
    ("code",): "Visual Studio Code",
    ("docker",): "Docker",
    ("dockerdesktop",): "Docker",
    ("pip", "cache"): "pip",
    ("uv", "cache"): "uv",
    ("npm-cache",): "npm",
    ("discord",): "Discord",
    ("spotify",): "Spotify",
    ("microsoft", "teams"): "Microsoft Teams",
}
CACHE_DIRS = {
    "cache",
    "code cache",
    "gpucache",
    "cache2",
    "cachestorage",
    "shadercache",
    "cacheddata",
    "caches",
    ".cache",
    "npm-cache",
    "_cacache",
}
ROOTS = {"program files", "program files (x86)", "programdata"}


def association(path: Path) -> tuple[str, str]:
    """Prefer specific product paths. Report weaker directory evidence separately."""
    dirs = tuple(x.casefold() for x in path.parts[:-1])
    for i in reversed(range(len(dirs))):
        part = dirs[i]
        tail = dirs[i + 1 :]
        if part == "steamapps" and tail[:1] == ("common",) and len(tail) > 1:
            return "Steam · " + tail[1][:70], "Steam library folder"
        if part == ".ollama" and tail[:1] == ("models",):
            return "Ollama", "Model directory"
        if part == ".cache" and tail[:1] == ("huggingface",):
            return "Hugging Face", "Model cache directory"
        if part == ".cache" and tail and tail[0] in ("pip", "uv"):
            return tail[0], "Package cache directory"
        if part == "appdata" and tail and tail[0] in {"local", "locallow", "roaming"}:
            tail = tail[1:]
            if tail[:1] == ("programs",):
                tail = tail[1:]
        elif part not in ROOTS:
            continue
        if not tail or tail[0] in {"temp", "tmp", "common files", "application data"}:
            return "", ""
        if tail[0] in {"packages", "windowsapps"} and len(tail) > 1:
            return tail[1].split("_")[0][:80], "Windows package directory"
        for signature, name in PRODUCTS.items():
            if tail[: len(signature)] == signature:
                return name, "Known product layout"
        if tail[0] in {"google", "microsoft", "adobe", "mozilla", "jetbrains"} and len(tail) > 1:
            return " ".join(tail[:2])[:80], "Publisher and folder names"
        return tail[0][:80], "Folder name only"
    return "", ""
