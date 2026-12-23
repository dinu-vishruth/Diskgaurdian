import os
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend import maintenance, pip_cache, windows
from backend.api import create_app
from backend.database import Store
from backend.monitoring import S
from backend.service import Guardian
from scripts.cache_smoke import wheel

PREVIEW = "/api/maintenance/preview"
DECIDE = "/api/maintenance/decide"
REVOKE = "/api/maintenance/revoke"
REQUEST = dict(drive="C", volume="C-id", allow_local_read=True)


@pytest.fixture
def lab(store, disks, settings):
    root = disks["C"].root / "pip" / "Cache" / "wheels"
    f = wheel(root)
    settings.battery_saver = False
    g = Guardian(store, lambda: disks, wheel_root=root)
    g.configure(settings)
    with TestClient(
        create_app(g, "token", 8123), base_url="http://127.0.0.1:8123", headers={"x-guardian": "token"}
    ) as c:
        yield g, c, f, root


def preview(c):
    r = c.post(PREVIEW, json=REQUEST)
    assert r.status_code == 200, r.text
    return r.json()


def decision(c, path, auto=False):
    r = preview(c)
    entry = next(x for x in r["wheels"] if x["path"] == str(path))
    return dict(
        preview=r["id"],
        identity=entry["identity"],
        confirmed=True,
        action="authorize_identical" if auto else "remove_once",
        minimum_hours=1 if auto else None,
    )


def authorize(c, path):
    r = c.post(DECIDE, json=decision(c, path, True))
    assert r.status_code == 200, r.text
    assert path.exists()
    return r.json()["id"]


def mature(monkeypatch):
    future = time.time_ns() + 7200 * 10**9
    monkeypatch.setattr(maintenance.time, "time_ns", lambda: future)


def pressure(disks, n=100):
    disks["C"] = replace(disks["C"], free=n)


def test_no_permission_with_setup_or_chat(lab, disks, store, monkeypatch):
    g, c, p, root = lab
    pressure(disks)
    monkeypatch.setattr(windows, "exclusive", lambda *a, **kw: pytest.fail("Unexpected content access"))
    g.tick()
    assert p.exists()
    assert c.post("/api/ask", json=dict(drive="C", text="yes clean the pip cache now")).is_success
    assert not g.maintenance.state().rules and not g.maintenance.state().receipts
    assert c.post(PREVIEW, json=REQUEST | dict(allow_local_read=False)).status_code == 409
    assert c.post(PREVIEW, json=REQUEST | dict(allow_local_read=1)).status_code == 422
    assert c.post(PREVIEW, json=REQUEST | dict(path=str(p))).status_code == 422
    assert c.post(PREVIEW, json=REQUEST | dict(volume="replacement")).status_code == 409
    assert c.post(PREVIEW, json=REQUEST, headers={"Origin": "http://example.com"}).status_code == 403
    assert (
        c.post(
            DECIDE, json=dict(action="remove_once", confirmed=True, identity="1:2", preview="a" * 32)
        ).status_code
        == 409
    )
    assert not store.proposals() and p.exists()


def test_unconfigured(store, disks):
    g = Guardian(store, lambda: disks, wheel_root=disks["C"].root / "wheels")
    with pytest.raises(ValueError, match="setup"):
        g.maintenance.preview(maintenance.InspectCache(**REQUEST))


def test_one_exact_file_verified(lab, disks, store):
    g, c, p, root = lab
    other = wheel(root, "f")
    different = other.read_bytes()
    before = p.stat().st_size
    g.investigate("C")
    assert store.items("C-id", str(p))
    body = decision(c, p)
    assert p.exists() and other.exists()
    original = g.discover

    def free():
        if not p.exists():
            pressure(disks, 550)
        return original()

    g.discover = free
    r = c.post(DECIDE, json=body).json()
    assert r["status"] == "verified" and r["verified_logical"] == before
    assert r["after"] == 550 and r["observed_delta"] == 50 and r["shortfall"] == 0
    assert not p.exists() and other.read_bytes() == different and p.with_name("origin.json").is_file()
    assert not store.items("C-id", str(p))
    assert c.post(DECIDE, json=body).status_code == 409
    state = c.get("/api/maintenance").json()
    assert state["receipts"] == [r] and not state["rules"]
    assert store.monitor("C-id").state == S.HEALTHY
    assert not store.proposals()


@pytest.mark.parametrize(
    "change",
    [
        "fake",
        "pattern",
        "age",
        "consent",
        "string",
        "different",
        "extra",
        "expired",
        "settings",
        "gate",
        "wrong_volume",
    ],
)
def test_reject_invalid_grants(change, lab, settings, disks):
    g, c, p, _ = lab
    body = decision(c, p)
    if change == "fake":
        body["preview"] = "a" * 32
    if change == "pattern":
        body["identity"] = "*"
    if change == "age":
        body.update(action="authorize_identical", minimum_hours=0)
    if change == "consent":
        body["confirmed"] = False
    if change == "string":
        body["confirmed"] = "true"
    if change == "different":
        body["identity"] = "1:3"
    if change == "extra":
        body["command"] = "purge"
    if change == "expired":
        snap = g.maintenance.previews[body["preview"]]
        g.maintenance.previews[body["preview"]] = replace(snap, deadline=0)
    if change == "settings":
        g.configure(settings)
    if change == "wrong_volume":
        disks["C"] = replace(disks["C"], volume="other")
    if change == "gate":
        with g.gate():
            assert c.post(DECIDE, json=body).status_code == 409
        return
    assert c.post(DECIDE, json=body).status_code in (409, 422)
    assert p.exists() and not g.maintenance.state().rules and not g.maintenance.state().receipts


@pytest.mark.parametrize(
    "change",
    ["bytes", "origin", "replacement", "hardlink", "hidden_stream", "locked", "cancel", "verification"],
)
def test_change_after_preview(change, lab, monkeypatch):
    g, c, p, _ = lab
    body = decision(c, p)
    if change == "bytes":
        st = p.stat()
        data = p.read_bytes().replace(b"example", b"changed")
        p.write_bytes(data)
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    if change == "origin":
        p.with_name("origin.json").write_text("{}")
    if change == "replacement":
        old = p.rename(p.with_suffix(".old"))
        p.write_bytes(old.read_bytes())
    if change == "hardlink":
        os.link(p, p.with_suffix(".linked"))
    if change == "hidden_stream":
        with open(str(p) + ":test", "wb") as stream:
            stream.write(b"data")
    if change == "cancel":
        monkeypatch.setattr(
            pip_cache.Budget, "check", lambda _: (_ for _ in ()).throw(pip_cache.Limited())
        )
    if change == "verification":
        monkeypatch.setattr(windows, "dispose", lambda f: None)
    if change == "locked":
        with windows.exclusive(p):
            r = c.post(DECIDE, json=body).json()
    else:
        r = c.post(DECIDE, json=body).json()
    assert p.exists() and r["verified_logical"] == 0 and r["observed_delta"] is None
    assert r["status"] == (
        "uncertain" if change == "verification" else "cancelled" if change == "cancel" else "failed"
    )
    assert c.post(DECIDE, json=body).status_code == 409


@pytest.mark.parametrize(
    "bad",
    [
        "untrusted",
        "wrong_name",
        "nonzip",
        "oversize",
        "missing",
        "origin_link",
        "invalid",
        "protected",
        "protected_origin",
        "sensitive",
        "noncanonical",
        "wrong_shard",
        "readonly",
    ],
)
def test_cache_evidence_is_mandatory(lab, bad, settings):
    g, c, p, root = lab
    origin = p.with_name("origin.json")
    if bad == "untrusted":
        origin.write_text(origin.read_text().replace("files.pythonhosted.org", "host.invalid"))
    if bad == "wrong_name":
        origin.write_text(origin.read_text().replace("demo", "other"))
    if bad == "missing":
        origin.unlink()
    if bad == "invalid":
        origin.write_text('{"url": 42}')
    if bad == "oversize":
        origin.write_bytes(b"x" * 16385)
    if bad == "nonzip":
        p.write_bytes(b"personal")
    if bad == "origin_link":
        os.link(origin, origin.with_suffix(".other"))
    if bad.startswith("protected"):
        settings.protected = [str(origin if bad == "protected_origin" else p.parent)]
        g.configure(settings)
    if bad == "sensitive":
        p = p.rename(p.with_name("secret-1.0-py3-none-any.whl"))
    if bad == "noncanonical":
        p = p.rename(p.with_name("something.whl"))
    if bad == "wrong_shard":
        p = p.rename(root / p.name)
    if bad == "readonly":
        p.chmod(0o444)
    try:
        assert not preview(c)["wheels"] and p.exists()
    finally:
        if bad == "readonly":
            p.chmod(0o666)


def test_automatic_one_per_cooldown_and_recovery_gap(lab, disks, monkeypatch, store):
    g, c, p, root = lab
    second = wheel(root, "c", "other")
    first_rule = authorize(c, p)
    authorize(c, second)
    assert "digest" not in str(c.get("/api/maintenance").json())
    g.tick()
    pressure(disks)
    g.tick()  # too young
    assert p.exists() and second.exists()
    mature(monkeypatch)
    g.investigate("C")  # manual scan carries no authority
    assert p.exists() and second.exists()
    g.investigate("C", "daily")
    state = g.maintenance.state()
    assert len(state.receipts) == 1 and state.receipts[0].rule == first_rule
    assert state.receipts[0].shortfall == 100 and state.receipts[0].observed_delta == 0
    assert store.monitor("C-id").state == S.LOW_STORAGE
    assert not p.exists() and second.exists()
    g.investigate("C", "daily")
    assert len(g.maintenance.state().receipts) == 1 and second.exists()
    store.set("cache_attempt:C-id", 0)
    pressure(disks, 110)
    g.investigate("C", "daily")
    assert second.exists()  # latched low, above trigger
    pressure(disks)
    g.investigate("C", "daily")
    assert not second.exists() and len(g.maintenance.state().receipts) == 2


@pytest.mark.parametrize(
    "cause", ["changed", "disabled", "revoked", "forgotten", "protected", "volume", "locked", "battery"]
)
def test_automatic_denials(cause, lab, store, settings, disks, monkeypatch):
    g, c, p, root = lab
    rule = authorize(c, p)
    mature(monkeypatch)
    pressure(disks)
    if cause == "changed":
        p.write_bytes(p.read_bytes().replace(b"example", b"changed"))
    if cause == "revoked":
        assert c.post(REVOKE, json=dict(id=rule)).is_success
    if cause == "disabled":
        settings.monitoring = False
        g.configure(settings)
    if cause == "forgotten":
        assert c.post("/api/forget", json={}).is_success
    if cause == "protected":
        settings.protected = [str(p)]
        g.configure(settings)
    if cause == "volume":
        disks["C"] = replace(disks["C"], volume="other")
    if cause == "battery":
        from types import SimpleNamespace

        settings.battery_saver = True
        g.configure(settings)
        monkeypatch.setattr(
            "backend.service.psutil.sensors_battery", lambda: SimpleNamespace(power_plugged=False)
        )
    if cause == "locked":
        with windows.exclusive(p):
            g.tick()
    else:
        g.tick()
    assert p.exists()
    state = g.maintenance.state()
    if cause in {"locked", "protected", "changed"}:
        assert not state.rules[0].active
    if cause in {"revoked", "forgotten"}:
        assert not state.rules
    assert all(x.verified_logical == 0 for x in state.receipts)


def test_crash_disarms_claim_before_mutation(lab, store, disks, monkeypatch):
    g, c, p, root = lab
    authorize(c, p)
    pressure(disks)
    mature(monkeypatch)

    class PowerLoss(BaseException):
        pass

    def crash(handle):
        raise PowerLoss()

    monkeypatch.setattr(windows, "dispose", crash)
    with pytest.raises(PowerLoss):
        g.tick()
    reopened = Store(store.path)
    try:
        fresh = Guardian(reopened, lambda: disks, wheel_root=root)
        state = fresh.maintenance.state()
        assert state.receipts[0].status == "interrupted" and not state.rules[0].active
        reopened.set("cache_attempt:C-id", 0)
        fresh.tick()
        assert p.exists() and len(fresh.maintenance.state().receipts) == 1
    finally:
        reopened.close()


def test_exact_rebuild_only_and_analytics(lab, store, disks, monkeypatch):
    g, c, p, _ = lab
    original = p.read_bytes()
    authorize(c, p)
    mature(monkeypatch)
    pressure(disks)
    g.tick()
    assert not p.exists()
    with p.open("xb") as f:
        f.write(original)
    store.set("cache_attempt:C-id", 0)
    g.investigate("C", "daily")
    assert not p.exists()
    state = c.get("/api/maintenance").json()
    assert state["rules"][0]["active"] and len(state["receipts"]) == 2
    assert all(r["status"] == "verified" for r in state["receipts"])
    reply = c.post("/api/ask", json=dict(drive="C", text="cleanup history")).json()
    assert ["Verified pip cache removal", len(original) * 2] in reply["evidence"][0]["rows"]


def test_recheck_pressure_after_inspection(lab, disks, monkeypatch):
    g, c, p, _ = lab
    authorize(c, p)
    mature(monkeypatch)
    pressure(disks)
    digest = pip_cache.Budget.digest

    def recovered(*args):
        value = digest(*args)
        pressure(disks, 250)
        return value

    monkeypatch.setattr(pip_cache.Budget, "digest", recovered)
    g.tick()
    assert p.exists() and g.maintenance.state().receipts[0].status == "failed"
    assert not g.maintenance.state().rules[0].active


def test_disconnect_after_disposal_has_no_recovery_claim(lab, disks, monkeypatch):
    g, c, p, _ = lab
    approve = decision(c, p)
    dispose = windows.dispose

    def disconnect(handle):
        dispose(handle)
        disks.pop("C")

    monkeypatch.setattr(windows, "dispose", disconnect)
    r = c.post(DECIDE, json=approve).json()
    assert not p.exists() and r["status"] == "uncertain"
    assert r["verified_logical"] == 0 and r["after"] is None and r["observed_delta"] is None


def test_stale_identity_rejected_before_content_access(lab, monkeypatch):
    g, c, p, _ = lab
    approve = decision(c, p)
    old = p.rename(p.with_suffix(".old"))
    p.write_bytes(old.read_bytes())
    monkeypatch.setattr(
        windows, "exclusive", lambda *args, **kwargs: pytest.fail("Read a different file")
    )
    assert c.post(DECIDE, json=approve).json()["status"] == "failed"
    assert p.exists()


def test_unsupported_or_unavailable_cache(lab, disks):
    g, c, p, root = lab
    disks["C"] = replace(disks["C"], fs="exFAT")
    assert c.post(PREVIEW, json=REQUEST).status_code == 409
    g.maintenance.root = None
    assert c.post(PREVIEW, json=REQUEST).status_code == 409
    assert p.exists()


def test_claim_after_permission_change_fails(lab, settings):
    g, c, p, _ = lab
    approve = decision(c, p, True)
    settings.protected = [str(p)]
    g.configure(settings)
    assert c.post(DECIDE, json=approve).status_code == 409 and not g.maintenance.state().rules
    assert p.exists()


def test_receipts_and_policy_pruned_on_history_clear(lab, store):
    g, c, p, root = lab
    alternate = wheel(root, "c", "other")
    authorize(c, p)
    assert c.post(DECIDE, json=decision(c, alternate)).json()["status"] == "verified"
    assert c.post("/api/forget", json={}).is_success
    assert c.get("/api/maintenance").json() == dict(rules=[], receipts=[])
    assert store.settings() and p.exists()
