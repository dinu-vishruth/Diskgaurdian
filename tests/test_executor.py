from pathlib import Path

import pytest

from backend import executor, windows
from backend.executor import Approvals
from backend.scanner import Item


@pytest.fixture
def transfer(store, disks, settings):
    store.save(settings)
    service = Approvals(store, lambda: disks)
    p = disks["C"].root / "Videos" / "film.mp4"
    p.write_bytes(b"recording")
    key = service.propose(settings.drives[0], Item.read(p), "D", True)
    dest = disks["D"].root / "DiskGuardian Transfers" / p.name
    return service, key, p, dest


@pytest.mark.parametrize(
    "case", ["changed", "locked", "disconnect", "conflict", "short", "interrupt", "stream"]
)
def test_failures(transfer, disks, monkeypatch, case):
    a, key, p, dest = transfer
    if case == "changed":
        p.write_bytes(b"modified")
    if case == "disconnect":
        del disks["D"]
    if case == "conflict":
        dest.parent.mkdir()
        dest.write_bytes(b"never overwrite")
    if case == "short":
        monkeypatch.setattr(executor, "copy_stream", lambda src, dst, activity: dst.write(b"not equal"))
    if case == "interrupt":
        monkeypatch.setattr(
            executor, "copy_stream", lambda src, dst, activity: (_ for _ in ()).throw(OSError())
        )
    if case == "stream":
        Path(str(p) + ":secret").write_bytes(b"extra")
    if case == "locked":
        with windows.exclusive(p):
            assert a.decide(key, "approved") in {"failed", "expired"}
    else:
        assert a.decide(key, "approved") in {"failed", "expired"}
    assert p.exists()
    if case == "conflict":
        assert dest.read_bytes() == b"never overwrite"
    else:
        assert not dest.exists()
    with pytest.raises(ValueError):
        a.decide(key, "approved")


def test_success_and_restore(transfer):
    a, key, p, dest = transfer
    assert a.decide(key, "approved") == "verified", a.read(key)[1].get("error")
    assert dest.read_bytes() == b"recording" and not p.exists()
    reverse = a.restore_supported_operation(key)
    assert dest.exists()
    assert a.decide(reverse, "approved") == "verified", a.read(reverse)[1].get("error")
    assert p.read_bytes() == b"recording" and not dest.exists()


def test_protect_and_repeat(transfer, settings):
    a, key, p, dest = transfer
    assert a.propose(settings.drives[0], Item.read(p), "D", True) == key
    assert a.decide(key, "protect_folder") == "protect_folder"
    with pytest.raises(ValueError):
        a.propose(settings.drives[0], Item.read(p), "D", True)
    assert p.exists() and not dest.exists()
