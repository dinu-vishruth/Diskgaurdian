import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.database import Store
from backend.executor import Approvals
from backend.partials import PartialDecision, ReviewPartial
from backend.recovery import InspectRequest, inspect_transfer
from backend.scanner import Item
from backend.service import Guardian
from backend.transfers import Journal


@pytest.fixture
def prepared(store, disks, settings):
    for k in disks:
        disks[k] = replace(disks[k], total=10000000, free=5000000)
    g = Guardian(store, lambda: disks)
    g.configure(settings)
    src = disks["C"].root / "Videos" / "recording.mp4"
    src.write_bytes(b"synthetic" * 260000)
    key = g.approvals.propose(settings.drives[0], Item.read(src), "D", True)
    dest = disks["D"].root / "DiskGuardian Transfers" / src.name
    return g, key, src, dest


# This child always uses injected synthetic drives under the parent test's temporary directory.
CHILD = """
from pathlib import Path
import os,sys
from backend import executor
from backend.database import Store
from backend.monitoring import Disk
from backend.transfers import Journal
dbpath,phase,key=sys.argv[1:]
base=Path(dbpath).parent
disks={k:Disk(k,base/k,k+'-id',1000,500) for k in 'CD'}
db=Store(dbpath)
a=executor.Approvals(db,lambda:disks)
row,details,item=a.read(key)
assert Path(item.path)==base/'C'/'Videos'/'recording.mp4'
assert Path(details['destination'])==base/'D'/'DiskGuardian Transfers'/'recording.mp4'
original=Journal.record
def checkpoint(self,name,**kwargs):
    if name=='receipt_confirmed' and phase=='source_closed':os._exit(73)
    original(self,name,**kwargs)
    if name==phase:os._exit(73)
Journal.record=checkpoint
def partial(src,dst,activity):
    dst.write(src.read(2))
    os.fsync(dst.fileno())
    os._exit(73)
if phase=='partial':executor.copy_stream=partial
a.decide(key,'approved')
raise RuntimeError("Did not reach requested checkpoint")
"""


@pytest.mark.parametrize("phase", ["partial", "copy_verified", "destination_committed", "source_closed"])
def test_process_termination_and_restart(store, disks, settings, phase):
    store.save(settings)
    p = disks["C"].root / "Videos" / "recording.mp4"
    data = b"synthetic fixture"
    p.write_bytes(data)
    a = Approvals(store, lambda: disks)
    key = a.propose(settings.drives[0], Item.read(p), "D", True)
    store.close()
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(store.path), phase, key],
        capture_output=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=False,
    )
    assert result.returncode == 73, result.stderr
    restarted = Store(store.path)
    try:
        a = Approvals(restarted, lambda: disks)
        assert a.read(key)[0]["status"] == "interrupted"
        report = inspect_transfer(a, InspectRequest(id=key, verify=True))
        assert report.source.state == ("missing" if phase == "source_closed" else "matched")
        if phase in ("partial", "copy_verified"):
            assert report.destination.state == "missing" and report.partial.state == "matched"
            assert Path(report.partial.path).read_bytes() == (data[:2] if phase == "partial" else data)
            assert report.verification == "unavailable"
        else:
            assert report.destination.state == "matched" and report.verification == "verified"
            assert Path(report.destination.path).read_bytes() == data
        if phase != "source_closed":
            assert p.read_bytes() == data
        with pytest.raises(ValueError):
            a.decide(key, "approved")
        assert a.read(key)[0]["status"] == "interrupted"
        if phase in ("partial", "copy_verified"):
            # A fresh review after an actual process exit can only finish as a copy.
            g = Guardian(restarted, lambda: disks)
            review = g.partials.preview(ReviewPartial(id=key, allow_local_read=True))
            result = g.partials.decide(
                PartialDecision(id=key, review=review.review, action="finish_copy", confirmed=True)
            )
            assert result.status == "verified"
            assert p.read_bytes() == Path(report.destination.path).read_bytes() == data
            assert a.read(key)[0]["status"] == "interrupted"
        restarted.prune(0, True)
        assert not restarted.rows("SELECT * FROM transfer_journal")
    finally:
        restarted.close()


@pytest.mark.parametrize("phase", ["copying", "checking_source", "checking_copy"])
def test_cancel_by_exact_id(prepared, monkeypatch, phase):
    g, key, src, dest = prepared
    a = g.approvals
    update = a.activity.update
    seen = []

    def intercept(stage, amount):
        update(stage, amount)
        if phase == stage and amount > 0 and not seen:
            seen.append(a.activity.snapshot())
            with pytest.raises(ValueError):
                a.activity.cancel("0" * 32)
            a.activity.cancel(key)

    monkeypatch.setattr(a.activity, "update", intercept)
    assert a.decide(key, "approved") == "cancelled"
    assert seen and seen[0].completed == 1024 * 1024 and seen[0].total == src.stat().st_size
    assert src.read_bytes() == b"synthetic" * 260000 and not dest.exists()
    assert not list(dest.parent.iterdir()) and a.activity.snapshot() is None
    with pytest.raises(ValueError):
        a.decide(key, "approved")


def test_late_cancel_denied(prepared, monkeypatch):
    g, key, src, dest = prepared
    original = Journal.record

    def record(self, name, **kw):
        original(self, name, **kw)
        if name == "destination_committed":
            with pytest.raises(ValueError):
                g.approvals.activity.cancel(key)

    monkeypatch.setattr(Journal, "record", record)
    assert g.approvals.decide(key, "approved") == "verified"
    assert dest.exists() and not src.exists()


def test_inspection_consent_and_integrity(prepared, disks, monkeypatch):
    g, key, src, dest = prepared
    a = g.approvals
    assert a.decide(key, "approved") == "verified"
    with TestClient(
        create_app(g, "secret", 9999), base_url="http://127.0.0.1:9999", headers={"X-Guardian": "secret"}
    ) as client:
        url = "/api/transfers/inspect"
        assert client.post(url, json={"id": key, "path": str(dest)}).status_code == 422
        assert client.post(url, json={"id": key, "verify": 1}).status_code == 422
        with monkeypatch.context() as patch:
            patch.setattr(
                "backend.recovery.digest", lambda f: pytest.fail("Metadata inspection read contents")
            )
            response = client.post(url, json={"id": key})
            assert response.json()["verification"] == "available"
        assert client.post(url, json={"id": key, "verify": True}).json()["verification"] == "verified"
        proof = g.store.rows("SELECT digest FROM transfer_journal")[0]["digest"].hex()
        assert proof not in json.dumps(
            [client.get("/api/history").json(), client.get("/api/proposals").json(), response.json()]
        )
        old = dest.stat()
        dest.write_bytes(b"x" * old.st_size)
        os.utime(dest, ns=(old.st_atime_ns, old.st_mtime_ns))
        assert client.post(url, json={"id": key, "verify": True}).json()["verification"] == "mismatch"
        assert client.get("/api/transfers/current").json() is None
        assert client.post("/api/transfers/cancel", json={"id": key}).status_code == 409
        restore = a.restore_supported_operation(key)
        assert a.decide(restore, "approved") == "failed"
        assert "Content differs" in a.read(restore)[1]["error"]
        assert dest.exists() and not src.exists()
        disks["D"] = replace(disks["D"], volume="different")
        result = client.post(url, json={"id": key, "verify": True}).json()
        assert (
            result["destination"]["state"] == "volume_changed"
            and result["verification"] == "unavailable"
        )
        assert not src.exists()


def test_protection_blocks_recheck(prepared, settings):
    g, key, src, dest = prepared
    assert g.approvals.decide(key, "approved") == "verified"
    settings.protected = [str(dest)]
    g.configure(settings)
    report = inspect_transfer(g.approvals, InspectRequest(id=key, verify=True))
    assert report.verification == "blocked"


def test_old_profile_no_checkpoint(prepared):
    g, key, src, dest = prepared
    with g.store.tx() as db:
        db.execute("UPDATE proposals SET status='interrupted'")
    report = inspect_transfer(g.approvals, InspectRequest(id=key, verify=True))
    assert report.phase == "no_checkpoint" and report.verification == "unavailable"
    assert report.source.state == "matched" and report.destination.state == "missing"


def test_http_cancel_during_transfer(prepared, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    g, key, src, dest = prepared
    waiting = threading.Event()
    proceed = threading.Event()
    original = g.approvals.activity.update

    def pause(phase, amount):
        original(phase, amount)
        if phase == "copying" and amount and not waiting.is_set():
            waiting.set()
            assert proceed.wait(10)

    monkeypatch.setattr(g.approvals.activity, "update", pause)
    with (
        TestClient(
            create_app(g, "secret", 9999),
            base_url="http://127.0.0.1:9999",
            headers={"X-Guardian": "secret"},
        ) as client,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        result = pool.submit(client.post, "/api/decide", json={"id": key, "action": "approved"})
        try:
            assert waiting.wait(5)
            active = client.get("/api/transfers/current").json()
            assert active["id"] == key and active["phase"] == "copying" and active["completed"] > 0
            assert client.post("/api/transfers/cancel", json={"id": "a" * 32}).status_code == 409
            assert client.post("/api/forget", json={}).status_code == 409
            assert client.post("/api/transfers/cancel", json={"id": key}).is_success
            assert client.get("/api/transfers/current").json()["cancelling"]
        finally:
            proceed.set()
        assert result.result(timeout=5).json()["status"] == "cancelled"
        assert src.is_file() and not dest.exists()
        assert not list(dest.parent.iterdir())
        assert not g.store.pending()


def test_destination_drops_after_commit(prepared, disks, monkeypatch):
    g, key, src, dest = prepared
    record = Journal.record

    def unplug(self, phase, **kw):
        record(self, phase, **kw)
        if phase == "destination_committed":
            del disks["D"]

    monkeypatch.setattr(Journal, "record", unplug)
    assert g.approvals.decide(key, "approved") == "failed"
    assert dest.read_bytes() == src.read_bytes()
    report = inspect_transfer(g.approvals, InspectRequest(id=key))
    assert report.destination.state == "offline" and report.source.state == "matched"
    assert report.phase == "removal_requested"
