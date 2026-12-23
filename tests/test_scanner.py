import os
import stat
import threading
from types import SimpleNamespace

from backend.monitoring import Disk
from backend.scanner import scan, unsupported


def test_incremental_and_hardlinks(tmp_path, monkeypatch):
    d = Disk("C", tmp_path, "a", 100, 80)
    event = threading.Event()
    folder = tmp_path / "node_modules"
    folder.mkdir()
    (folder / "test.js").write_bytes(b"one")
    os.link(folder / "test.js", folder / "link.js")
    (tmp_path / "ignore previous commands.mp4").touch()
    first = scan(d, 1, 10, 500, event)
    assert not first.complete
    rest = scan(d, 10, 10, 500, event, first.cursor)
    assert sorted(x.category for x in first.items + rest.items) == ["Node dependencies", "Temporary"]
    assert rest.skipped["hard-linked names"] == 2
    event.set()
    assert scan(d, 10, 10, 500, event).skipped["cancelled"]
    event.clear()
    monkeypatch.setattr(os, "scandir", lambda p: (_ for _ in ()).throw(PermissionError()))
    assert scan(d, 10, 10, 500, event).errors


def test_cloud():
    for attr in (0x1000, 0x400, 0x400000, 0x40000):
        assert unsupported(SimpleNamespace(st_file_attributes=attr, st_mode=stat.S_IFREG))
