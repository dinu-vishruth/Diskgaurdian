"""Every drive, transfer and temporary file here is a disposable test fixture."""

import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import windows
from backend.api import create_app
from backend.database import Store, uid
from backend.partials import PartialDecision, ReviewPartial
from backend.recovery import InspectRequest, inspect_transfer
from backend.scanner import Item
from backend.service import Guardian
from backend.transfers import Journal

PAYLOAD = b"original" + bytes(range(256)) * 4097
PREFIX = PAYLOAD[:123]
PREVIEW = "/api/transfers/partial/preview"
DECIDE = "/api/transfers/partial/decide"


@pytest.fixture
def lab(store, disks, settings):
    for k in "CD":
        disks[k] = replace(disks[k], total=10**7, free=6 * 10**6)
    g = Guardian(store, lambda: disks)
    g.configure(settings)
    src = disks["C"].root / "Videos" / "test.mp4"
    src.write_bytes(PAYLOAD)
    key = g.approvals.propose(settings.drives[0], Item.read(src), "D", True)
    dest = disks["D"].root / "DiskGuardian Transfers" / src.name
    dest.parent.mkdir()
    part = dest.with_name(".guardian-" + uid() + ".partial")
    part.write_bytes(PREFIX)
    Journal(store, key).record("copying", partial=str(part), identity=Item.read(part).identity)
    with store.tx() as c:
        c.execute("UPDATE proposals SET status='interrupted' WHERE id=?", (key,))
    yield g, key, src, dest, part
    if src.exists():
        assert src.read_bytes() == PAYLOAD


def preview(lab):
    g, key, *_ = lab
    return g.partials.preview(ReviewPartial(id=key, allow_local_read=True))


def decision(review, action="finish_copy"):
    return PartialDecision(id=review.id, review=review.review, action=action, confirmed=True)


def client(g):
    return TestClient(
        create_app(g, "secret", 8123), base_url="http://127.0.0.1:8123", headers={"X-Guardian": "secret"}
    )


@pytest.mark.parametrize("action", ["finish_copy", "discard_partial"])
@pytest.mark.parametrize("complete", [False, True])
def test_review_and_decision(lab, store, action, complete):
    g, key, src, dest, part = lab
    if complete:
        part.write_bytes(PAYLOAD)
        Journal(store, key).record("copy_verified", digest=hashlib.sha256(PAYLOAD).digest())
    before = part.read_bytes()
    identity = Item.read(part).identity
    with client(g) as c:
        inspected = c.post("/api/transfers/inspect", json={"id": key}).json()
        assert inspected["can_review_partial"]
        review = c.post(PREVIEW, json={"id": key, "allow_local_read": True}).json()
        assert review["source"] == str(src) and review["partial"] == str(part)
        assert review["can_finish"] and review["remaining"] == len(PAYLOAD) - len(before)
        assert part.read_bytes() == before and not dest.exists()
        body = dict(id=key, review=review["review"], action=action, confirmed=True)
        result = c.post(DECIDE, json=body)
        assert result.status_code == 200, result.text
        receipt = result.json()
        assert receipt["status"] == "verified" and receipt["free_delta"] == 0
        assert not part.exists() and src.read_bytes() == PAYLOAD
        assert c.post(DECIDE, json=body).status_code == 409
        assert c.post(PREVIEW, json={"id": key, "allow_local_read": True}).status_code == 409
        row = c.get("/api/proposals").json()[0]
        assert row["status"] == "interrupted" and row["partial_recovery"] == receipt
        assert "verified_logical" not in row
        if action == "finish_copy":
            assert dest.read_bytes() == PAYLOAD and Item.read(dest).identity == identity
            assert receipt["verified_removed"] == 0
            assert (
                inspect_transfer(g.approvals, InspectRequest(id=key, verify=True)).verification
                == "verified"
            )
        else:
            assert not dest.exists() and receipt["verified_removed"] == len(before)
        evidence = json.dumps([row, review, c.get("/api/history").json()])
        assert hashlib.sha256(PAYLOAD).hexdigest() not in evidence
        assert "digest" not in evidence and "fingerprint" not in evidence
        assert c.post("/api/decide", json={"id": key, "action": "approved"}).status_code == 409
        assert c.post("/api/forget", json={}).is_success
        assert not store.rows("SELECT * FROM transfer_journal") and not store.proposals()


def test_read_boundary(lab, monkeypatch):
    g, key, src, dest, part = lab
    monkeypatch.setattr(windows, "exclusive", lambda *a, **kw: pytest.fail("Unexpected read"))
    with client(g) as c:
        body = {"id": key, "allow_local_read": True}
        assert c.post(PREVIEW, json=body, headers={"X-Guardian": "bad"}).status_code == 403
        assert c.post(PREVIEW, json=body | {"path": str(src)}).status_code == 422
        assert c.post(PREVIEW, json=body | {"allow_local_read": 1}).status_code == 422
        assert c.post(PREVIEW, json=body | {"allow_local_read": False}).status_code == 409
        assert c.post("/api/transfers/inspect", json={"id": key}).json()["can_review_partial"]
        assert (
            c.post(DECIDE, json=dict(id=key, review=uid(), action="move", confirmed=True)).status_code
            == 422
        )
        assert (
            c.post(
                DECIDE, json=dict(id=key, review=uid(), action="finish_copy", confirmed=True)
            ).status_code
            == 409
        )
    assert part.read_bytes() == PREFIX


@pytest.mark.parametrize(
    "change",
    [
        "wrong_id",
        "expired",
        "unconfirmed",
        "settings",
        "changed_source",
        "changed_part",
        "lost_target",
        "conflict",
        "new_stream",
        "locked_original",
        "protected",
    ],
)
def test_changed_after_preview(lab, settings, disks, change):
    g, key, src, dest, part = lab
    p = preview(lab)
    choice = decision(p, "discard_partial")
    if change == "wrong_id":
        choice.id = uid()
    elif change == "expired":
        token = g.partials.reviews[p.review]
        g.partials.reviews[p.review] = replace(token, expires=0)
    elif change == "unconfirmed":
        choice.confirmed = False
    elif change in {"settings", "protected"}:
        if change == "protected":
            settings.protected = [str(part)]
        g.configure(settings)
    elif change == "lost_target":
        disks["D"] = replace(disks["D"], volume="other")
    elif change == "conflict":
        dest.write_bytes(b"existing")
    elif change in {"changed_source", "changed_part"}:
        path = src if change == "changed_source" else part
        previous = path.stat()
        with path.open("r+b") as f:
            f.seek(-1, 2)
            f.write(b"!")
        os.utime(path, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    elif change == "new_stream":
        Path(str(part) + ":extra").write_bytes(b"more")
    try:
        if change == "locked_original":
            with windows.exclusive(src):
                assert g.partials.decide(choice).status == "failed"
        else:
            with client(g) as c:
                resp = c.post(DECIDE, json=choice.model_dump())
                assert resp.status_code == 409 or resp.json()["status"] == "failed"
        assert part.exists()
        assert not dest.exists() or dest.read_bytes() == b"existing"
        assert src.exists()
        with pytest.raises(ValueError):
            g.partials.decide(decision(p))
    finally:
        if change == "changed_source":
            src.write_bytes(PAYLOAD)


@pytest.mark.parametrize(
    "case",
    [
        "wrong_content",
        "empty",
        "longer",
        "replaced",
        "link",
        "protected",
        "managed",
        "wrong_phase",
        "wrong_checkpoint",
        "no_journal",
        "wrong_path",
        "missing_original",
        "other_volume",
    ],
)
def test_ineligible_temp(lab, case, store, settings, disks):
    g, key, src, dest, part = lab
    if case == "wrong_content":
        part.write_bytes(b"unrelated")
    if case == "empty":
        part.write_bytes(b"")
    if case == "longer":
        part.write_bytes(PAYLOAD + b"x")
    if case == "replaced":
        part.rename(part.with_suffix(".old"))
        part.write_bytes(PREFIX)
    if case == "link":
        os.link(part, part.with_suffix(".other"))
    if case == "protected":
        settings.protected = [str(part)]
        g.configure(settings)
    if case == "managed":
        (part.parent / "pyproject.toml").touch()
    if case == "wrong_phase":
        Journal(store, key).record("destination_committed")
    if case == "wrong_checkpoint":
        Journal(store, key).record("copy_verified", digest=b"bad")
    if case == "no_journal":
        with store.tx() as db:
            db.execute("DELETE FROM transfer_journal")
    if case == "wrong_path":
        Journal(store, key).record("copying", partial=str(src))
    if case == "missing_original":
        src.rename(src.with_name("old.mp4"))
    if case == "other_volume":
        disks["C"] = replace(disks["C"], volume="other")
    contents = part.read_bytes()
    with pytest.raises((ValueError, OSError)):
        preview(lab)
    assert part.read_bytes() == contents and not dest.exists()


def test_budget_before_and_after_preview(lab, disks):
    g, key, src, dest, part = lab
    p = preview(lab)
    disks["D"] = replace(disks["D"], free=p.remaining)
    assert g.partials.decide(decision(p)).status == "failed"
    p = preview(lab)
    assert not p.can_finish
    with pytest.raises(ValueError):
        g.partials.decide(decision(p))
    assert part.read_bytes() == PREFIX
    assert g.partials.decide(decision(preview(lab), "discard_partial")).status == "verified"
    assert not part.exists() and not dest.exists()


@pytest.mark.parametrize("phase", ["checking_partial", "copying", "checking_copy"])
def test_cancel_does_not_promote(lab, phase, monkeypatch):
    g, key, src, dest, part = lab
    p = preview(lab)
    activity = g.approvals.activity
    update = activity.update

    def interrupt(name, n):
        if phase == name and n > len(PREFIX):
            activity.cancel(key)
        update(name, n)

    monkeypatch.setattr(activity, "update", interrupt)
    assert g.partials.decide(decision(p)).status == "cancelled"
    assert not dest.exists() and PAYLOAD.startswith(part.read_bytes()) and src.exists()
    assert not activity.snapshot()
    monkeypatch.setattr(activity, "update", update)
    assert g.partials.decide(decision(preview(lab))).status == "verified"
    assert dest.read_bytes() == PAYLOAD


def test_destination_appears_at_commit(lab, monkeypatch):
    g, key, src, dest, part = lab
    original = windows.commit

    def collision(file, p):
        dest.write_bytes(b"new")
        original(file, p)

    monkeypatch.setattr(windows, "commit", collision)
    assert g.partials.decide(decision(preview(lab))).status == "uncertain"
    assert part.read_bytes() == PAYLOAD and dest.read_bytes() == b"new"


def test_volume_lost_after_removal(lab, monkeypatch, disks):
    g, key, src, dest, part = lab
    original = windows.dispose

    def unplug(file):
        original(file)
        disks.pop("D")

    monkeypatch.setattr(windows, "dispose", unplug)
    result = g.partials.decide(decision(preview(lab), "discard_partial"))
    assert result.status == "uncertain" and result.verified_removed == 0 and result.free_delta is None


def test_restart_during_recovery(lab, store, disks, monkeypatch):
    g, key, src, dest, part = lab
    p = preview(lab)
    monkeypatch.setattr(windows, "commit", lambda *args: (_ for _ in ()).throw(SystemExit()))
    with pytest.raises(SystemExit):
        g.partials.decide(decision(p))
    store.close()
    db = Store(store.path)
    try:
        restarted = Guardian(db, lambda: disks)
        assert db.proposals()[0]["partial_recovery"]["status"] == "interrupted"
        with pytest.raises(ValueError):
            restarted.partials.decide(decision(p))
        assert part.read_bytes() == PAYLOAD and not dest.exists() and src.exists()
    finally:
        db.close()


def test_final_integrity_failure_never_promotes(lab, monkeypatch):
    g, key, src, dest, part = lab
    p = preview(lab)
    monkeypatch.setattr("backend.partials.digest", lambda *args: b"unexpected")
    result = g.partials.decide(decision(p))
    assert result.status == "uncertain" and not dest.exists()
    assert part.exists() and src.read_bytes() == PAYLOAD


def test_final_rename_interruption_is_inspectable(lab, monkeypatch, store, disks):
    g, key, src, dest, part = lab
    original = windows.commit

    def stop_after_rename(out, path):
        original(out, path)
        raise SystemExit()

    monkeypatch.setattr(windows, "commit", stop_after_rename)
    with pytest.raises(SystemExit):
        g.partials.decide(decision(preview(lab)))
    store.close()
    db = Store(store.path)
    try:
        restarted = Guardian(db, lambda: disks)
        report = inspect_transfer(restarted.approvals, InspectRequest(id=key, verify=True))
        assert report.verification == "verified" and not report.can_review_partial
        assert db.proposals()[0]["partial_recovery"]["status"] == "interrupted"
        assert src.read_bytes() == dest.read_bytes() == PAYLOAD and not part.exists()
    finally:
        db.close()


def test_timeout_or_cancel_preserves_preview_files(lab, monkeypatch):
    g, key, src, dest, part = lab
    with monkeypatch.context() as patch:
        patch.setattr(
            "backend.partials.time",
            type("Clock", (), {"monotonic": iter([0, 1, 1, 1000]).__next__}),
        )
        with pytest.raises(ValueError, match="timed out"):
            preview(lab)
    g.stop.set()
    with pytest.raises(ValueError, match="cancelled"):
        preview(lab)
    assert not g.partials.reviews and not g.approvals.activity.snapshot()
    assert part.read_bytes() == PREFIX and not dest.exists()


def test_no_discard_after_access_error(lab, monkeypatch):
    g, key, src, dest, part = lab
    p = preview(lab)

    def denied(path):
        raise PermissionError()

    monkeypatch.setattr("backend.partials.require_absent", denied)
    result = g.partials.decide(decision(p, "discard_partial"))
    assert result.status == "failed" and part.read_bytes() == PREFIX
