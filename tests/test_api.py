from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.database import Store
from backend.service import Busy, Guardian, quiet


@pytest.fixture
def app(store, disks):
    service = Guardian(store, lambda: disks)
    with TestClient(
        create_app(service, "token", 8123),
        base_url="http://127.0.0.1:8123",
        headers={"x-guardian": "token"},
    ) as client:
        yield service, client


def test_authority(app, settings):
    g, c = app
    assert c.get("/api/overview").json()["settings"] is None
    for headers in (
        {"X-Guardian": "wrong"},
        {"Origin": "http://evil.test"},
        {"Host": "localhost:8123"},
        {"Sec-Fetch-Site": "cross-site"},
    ):
        assert c.post("/api/settings", json=settings.model_dump(), headers=headers).status_code == 403
    assert c.post("/api/investigate", json={"drive": "C"}).status_code == 409
    assert c.post("/api/settings", json={"drives": []}).status_code == 422
    assert c.post("/api/settings", json=settings.model_dump()).is_success
    assert c.get("/api/schema").is_success
    assert c.get("/api/overview").json()["disks"][0]["state"] == "HEALTHY"
    settings.drives[0].trigger = 60
    settings.drives[0].target = 80
    assert c.post("/api/settings", json=settings.model_dump()).is_success
    assert c.get("/api/overview").json()["disks"][0]["state"] == "LOW_STORAGE"


def test_api_copy(app, disks, settings):
    g, c = app
    p = disks["C"].root / "Videos" / "me.mp4"
    p.write_bytes(b"movie")
    assert c.post("/api/settings", json=settings.model_dump()).is_success
    assert c.post("/api/investigate", json={"drive": "C"}).status_code == 202
    assert g.lock.acquire(timeout=4)
    g.lock.release()
    result = c.get("/api/files?drive=C").json()
    assert result[0]["policy"][0] == "B"
    assert c.post("/api/ask", json=dict(drive="C", text="yes move it")).is_success
    assert not c.get("/api/proposals").json()
    body = dict(drive="C", target="D", identity=result[0]["identity"], remove=False)
    key = c.post("/api/propose", json=body).json()["id"]
    assert not (disks["D"].root / "DiskGuardian Transfers").exists()
    assert c.post("/api/decide", json=dict(id=key, action="approved")).json()["status"] == "verified"
    assert p.read_bytes() == (disks["D"].root / "DiskGuardian Transfers" / p.name).read_bytes()
    assert c.post("/api/decide", json=dict(id=key, action="approved")).status_code == 409
    assert c.post("/api/forget", json={}).is_success
    assert not c.get("/api/files?drive=C").json()


def test_scheduler(tmp_path, disks, settings):
    disks["C"] = replace(disks["C"], free=100)
    p = disks["C"].root / "Videos" / "a.mp4"
    p.write_bytes(b"video")
    folder = disks["C"].root / "data"
    folder.mkdir()
    db = Store(folder / "database.sqlite")
    settings.battery_saver = False
    g = Guardian(db, lambda: disks)
    g.configure(settings)
    with g.gate(), pytest.raises(Busy):
        g.tick()
    g.tick()
    g.tick()
    assert len(db.reports("C-id")) == 1 and db.items("C-id") and db.monitor("C-id").low
    settings.auto_index_cleanup = True
    g.configure(settings)
    m = db.monitor("C-id")
    m.investigated = 0
    db.persist("C-id", m)
    g.tick()
    assert not db.items("C-id") and db.monitor("C-id").low
    assert p.exists()
    settings.quiet_start = "22:00"
    settings.quiet_end = "07:00"
    assert quiet(settings, "02:00") and not quiet(settings, "10:00")
    db.close()
