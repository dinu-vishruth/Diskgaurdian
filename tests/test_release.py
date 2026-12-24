import io
import json
import stat
import zipfile

import pytest

from scripts.distribution import ROOT, entries
from scripts.release import validate_archive
from scripts.verify import MANIFEST, inventory, verify


@pytest.mark.parametrize(
    "name",
    [
        "app/../outside",
        "app/C:/path",
        "app/CON.txt",
        "app/trailing. ",
        "app/link:stream",
        "app/a\\b",
        "other/app.js",
        "/app/file",
        "app/storage.sqlite",
        "app/.env",
        "app/session.dpapi",
        "app/secret.log",
        "app/extra.pth",
    ],
)
def test_unsafe_archive_rejected(name):
    with zipfile.ZipFile(io.BytesIO(), "w") as z:
        z.writestr(name, b"sample")
        with pytest.raises(ValueError):
            validate_archive(z, "app")


def test_duplicate_paths_and_links_rejected():
    with zipfile.ZipFile(io.BytesIO(), "w") as z:
        z.writestr("app/File", b"one")
        z.writestr("app/file", b"two")
        with pytest.raises(ValueError, match="duplicate"):
            validate_archive(z, "app")
    with zipfile.ZipFile(io.BytesIO(), "w") as z:
        item = zipfile.ZipInfo("app/link")
        item.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(item, b"file")
        with pytest.raises(ValueError, match="link"):
            validate_archive(z, "app")


@pytest.mark.parametrize("change", ["modified", "missing", "unexpected", "manifest"])
def test_install_verification_detects_changes(tmp_path, change):
    path = tmp_path / "app.js"
    path.write_text("sample")
    manifest = tmp_path / MANIFEST
    manifest.write_text(json.dumps(inventory(tmp_path)))
    assert verify(tmp_path) == 1
    if change == "modified":
        path.write_text("change")
    elif change == "missing":
        path.unlink()
    elif change == "manifest":
        manifest.write_text("{}")
    else:
        (tmp_path / "notes.txt").write_text("extra")
    with pytest.raises(ValueError):
        verify(tmp_path)


def test_release_scope(tmp_path):
    source = {p.relative_to(ROOT).as_posix() for p in entries("source")}
    assert {
        "scripts/release-files.json",
        "backend/http_guard.py",
        "tests/test_release.py",
        "uv.lock",
    } <= source
    assert not any(p.startswith("frontend/dist/") for p in source)
    for folder in ["backend", "tests", "scripts", "frontend/src", "frontend/tests"]:
        for p in (ROOT / folder).iterdir():
            if p.is_file() and p.suffix in {".py", ".tsx", ".ts", ".sql", ".css"}:
                assert p.relative_to(ROOT).as_posix() in source
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    manifest = scripts / "release-files.json"
    (tmp_path / "private.json").write_text("{}")
    expected = tmp_path / "public.md"
    expected.write_text("ok")
    manifest.write_text(json.dumps({"shared": ["public.md"], "source": []}))
    assert list(entries("source", tmp_path)) == [expected]
    manifest.write_text(json.dumps({"shared": ["../public.md"], "source": []}))
    with pytest.raises(ValueError):
        list(entries("source", tmp_path))
