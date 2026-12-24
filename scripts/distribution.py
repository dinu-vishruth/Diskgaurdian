"""Inputs shared by the portable and source builds."""

import json
import tomllib
from pathlib import Path

from scripts.verify import regular, validate_name

ROOT = Path(__file__).resolve().parents[1]


def entries(target, root=ROOT):
    manifest = root / "scripts/release-files.json"
    groups = json.loads(manifest.read_text(encoding="utf-8"))
    names = groups["shared"] + groups[target]
    if len({x.casefold() for x in names}) != len(names):
        raise ValueError("Duplicate release path")
    for name in sorted(names):
        validate_name(name)
        file = root
        for part in name.split("/"):
            file = file / part
            is_file = regular(file)
        if not is_file:
            raise ValueError("Expected a regular build input")
        yield file


def build_info(installed, root=ROOT):
    def read(name):
        return (root / name).read_text(encoding="utf-8")

    project = tomllib.loads(read("pyproject.toml"))["project"]
    version = project["version"]
    locked = {p["name"]: p["version"] for p in tomllib.loads(read("uv.lock"))["package"]}
    npm = json.loads(read("frontend/package-lock.json"))
    ui = json.loads(read("frontend/package.json"))
    if any(
        v != version
        for v in [
            locked[project["name"]],
            ui["version"],
            npm["version"],
            npm["packages"][""]["version"],
            json.loads(read("docs/openapi.json"))["info"]["version"],
        ]
    ):
        raise ValueError("Inconsistent project versions")
    drift = {}
    for name, actual in installed.items():
        wanted = locked.get(name)
        if wanted != actual:
            drift[name] = {"locked": wanted, "installed": actual}
    for section in ("dependencies", "devDependencies"):
        for name, expected in ui[section].items():
            path = "node_modules/" + name
            if (
                npm["packages"][path]["version"] != expected
                or json.loads(read("frontend/" + path + "/package.json"))["version"] != expected
            ):
                raise ValueError("Frontend dependency mismatch: " + name)
    return {
        "version": version,
        "python_packages": installed,
        "runtime_drift": drift,
        "frontend_dependencies": ui["dependencies"],
        "signed": False,
    }
