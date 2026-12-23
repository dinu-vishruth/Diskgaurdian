"""Synthetic capacity series only. No desktop integration or real volume discovery."""

import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.analysis import history
from backend.api import create_app
from backend.config import Settings
from backend.database import Store
from backend.forecast import DAY, backtest, describe
from backend.monitoring import S
from backend.service import Guardian

END = 50 * DAY


def series(store, disk, readings, end=END):
    for i, free in enumerate(reversed(readings)):
        store.sample(replace(disk, free=free), end - i * DAY)
    return history(store, disk.volume, 100, end)


def test_trend_and_holdout(store, disks):
    h = series(store, disks["C"], range(820, 499, -20))
    f = h["forecast"]
    assert f["status"] == "projected" and f["consistent"]
    assert f["daily"] == f["recent_daily"] == f["fast_daily"] == f["slow_daily"] == 20
    assert f["trigger_days"] == h["days"] == 20
    assert f["full_days"] == 25
    assert f["checks"] == 7 and f["median_error"] == 0
    assert h["changes"] == {"week": 140, "day": 20}
    points = [dict(at=i * DAY, free=n) for i, n in enumerate([100, 90, 80, 70, 13])]
    assert backtest(points) == [47]


@pytest.mark.parametrize(
    "readings,status",
    [
        ([900, 800, 700], "collecting"),
        ([500] * 12, "steady"),
        ([500, 520, 530, 540, 560], "steady"),
        ([500, 600] * 6, "variable"),
        ([900, 800, 700, 600, 500, 400, 450, 500, 550], "variable"),
    ],
)
def test_no_unjustified_dates(store, disks, readings, status):
    f = series(store, disks["C"], readings)["forecast"]
    assert f["status"] == status and not f["consistent"]
    assert f["trigger_days"] is None and f["full_days"] is None
    assert "beyond" not in describe(f)


def test_preliminary_horizon_and_current_limit(store, disks):
    d = disks["C"]
    f = series(store, d, [503, 502, 501, 500])["forecast"]
    assert f["status"] == "projected" and f["trigger_days"] is None and not f["consistent"]
    assert "beyond 90 days" in describe(f)
    for free, trigger_days, full in [
        (190, 90, None),
        (101, 1, None),
        (100, 0, None),
        (50, 0, 50),
        (0, 0, 0),
    ]:
        current = history(store, d.volume, 100, END, disk=replace(d, free=free))["forecast"]
        assert current["trigger_days"] == trigger_days and current["full_days"] == full
    assert "no free space" in describe(current)


def test_sampling_bias_one_outlier_and_bounds(store, disks):
    d = disks["C"]
    series(store, d, [900 - 10 * i if i != 32 else 155 for i in range(41)])
    for i in range(1500):
        store.sample(replace(d, free=200), END - 9 * DAY + 1 + i)
    store.sample(replace(d, free=0), END + 1)
    h = history(store, d.volume, 100, END)
    assert h["count"] == 1541 and len(h["points"]) <= 240
    f = h["forecast"]
    assert f["anchors"] == 31 and f["daily"] == 10 and f["free"] == 500
    assert f["trigger_days"] == 40 and f["full_days"] == 50


def test_resize_return_and_gaps(store, disks):
    d = disks["C"]
    series(store, d, [700, 600, 500, 400], END - 8 * DAY)
    for offset in [2, 1, 0]:
        store.sample(d, END - offset * DAY)
    f = history(store, d.volume, 100, END)["forecast"]
    assert f["status"] == "collecting" and f["anchors"] == 3
    store.sample(replace(d, total=2000), END + 1)
    assert history(store, d.volume, 100, END + 1, disk=d)["count"] == 0
    store.sample(d, END + 2)
    h = history(store, d.volume, 100, END + 2)
    assert h["count"] == 1 and h["daily"] is None and h["changes"] == {}


def test_irregular_checks_stale_and_same_timestamp(store, disks):
    d = disks["C"]
    for i in range(8):
        hours = 24 * i + (i % 2) * 3
        store.sample(replace(d, free=400 + hours), END - hours * 3600)
    store.sample(replace(d, free=400), END)
    h = history(store, d.volume, 100, END)
    assert len(h["points"]) == 8 and h["forecast"]["daily"] == 24
    stale = history(store, d.volume, 100, END + 2 * DAY)
    assert stale["forecast"]["status"] == "stale" and stale["days"] is None


def test_local_api_consent_and_fresh_settings(store, disks, settings, monkeypatch):
    g = Guardian(store, lambda: disks)
    with TestClient(create_app(g, "key", 8123), base_url="http://127.0.0.1:8123") as c:
        url = "/api/forecast?drive=C"
        assert c.get(url).status_code == 403
        c.headers.update({"X-Guardian": "key"})
        assert c.get(url).status_code == 409
        assert c.get("/api/forecast?drive=abc").status_code == 422
        settings.provider = "ollama"
        settings.model = "unavailable"
        g.configure(settings)
        d = disks["C"]
        series(store, d, range(660, 499, -20), time.time())
        initial = c.get(url).json()
        assert initial["trigger_days"] == pytest.approx(20)
        assert c.get("/api/overview").json()["disks"][0]["history"]["forecast"] == initial
        assert c.get("/api/forecast?drive=D").status_code == 409
        settings.drives[0].trigger = 15
        g.configure(settings)
        assert c.get(url).json()["trigger_days"] == pytest.approx(17.5)

        def deny(*args, **kwargs):
            pytest.fail("Forecast must not invoke a model, scan or read indexed files")

        monkeypatch.setattr("backend.agent.LLMProvider", deny)
        monkeypatch.setattr(g, "investigate", deny)
        monkeypatch.setattr(store, "items", deny)
        count = store.rows("SELECT count(*) AS n FROM samples")[0]["n"]
        answer = c.post(
            "/api/ask", json={"drive": "C", "text": "When will my C drive run out of space?"}
        ).json()
        assert answer["source"] == "offline" and answer["inference"]["rounds"] == 0
        assert "17.5 days" in answer["message"] and "25.0 days" in answer["message"]
        assert "Run an investigation" not in answer["message"]
        assert (
            answer["step"]["page"] == "Overview"
            and answer["evidence"][0]["name"] == "get_storage_forecast"
        )
        saved = c.post(
            "/api/searches", json={"drive": "C", "turn": answer["id"], "title": "Timing"}
        ).json()
        disks["C"] = replace(d, free=150)
        replay = c.post("/api/ask", json={"drive": "C", "search": saved["id"]}).json()
        assert "at or below" in replay["message"]
        assert store.rows("SELECT count(*) AS n FROM samples")[0]["n"] == count
        assert not store.proposals()
        disks["C"] = replace(d, volume="other")
        assert c.get(url).status_code == 409
        disks["C"] = d
        assert c.post("/api/forget", json={}).is_success
        assert c.get(url).json()["status"] == "collecting"


@pytest.mark.parametrize("invalid", [0, 91, 1.5, True, "4"])
def test_invalid_lead_time(settings, invalid):
    data = settings.model_dump()
    data["drives"][0]["warning_days"] = invalid
    with pytest.raises(ValueError):
        Settings.model_validate(data)


def monitor_setup(store, disks, settings, warning=21, days=8):
    alerts = []
    settings.drives[0].warning_days = warning
    settings.battery_saver = False
    g = Guardian(store, lambda: disks, notify=alerts.append)
    g.configure(settings)
    d = disks["C"]
    t = time.time()
    for i in range(1, days + 1):
        store.sample(replace(d, free=d.free + 20 * i), t - i * DAY)
    return g, alerts


@pytest.mark.parametrize("mode", ["off", "disabled", "quiet", "paused", "short", "tentative", "missing"])
def test_warning_suppression(store, disks, settings, mode):
    settings.notifications = mode != "disabled"
    settings.monitoring = mode != "paused"
    if mode == "quiet":
        settings.quiet_start = settings.quiet_end = "01:00"
    g, alerts = monitor_setup(
        store, disks, settings, {"off": None, "short": 5}.get(mode, 21), 3 if mode == "tentative" else 8
    )
    if mode == "missing":
        disks.pop("C")
    g.tick()
    assert not alerts and not store.rows("SELECT * FROM events WHERE kind='notification'")


def test_warning_persists_without_suppressing_real_alert(store, disks, settings, monkeypatch):
    g, alerts = monitor_setup(store, disks, settings)
    scans = []
    monkeypatch.setattr(g, "investigate", lambda *args: scans.append(args))
    g.tick()
    assert len(alerts) == 1 and "21 days" in alerts[0]
    assert not scans and not store.proposals() and not g.maintenance.state().receipts
    m = store.monitor("C-id")
    assert m.state == S.HEALTHY and m.warned and not m.low and m.notified == 0
    m.forecast_notified = 0
    store.persist("C-id", m)
    g.tick()
    assert len(alerts) == 1
    reopened = Store(store.path)
    try:
        assert reopened.monitor("C-id").warned
    finally:
        reopened.close()
    disks["C"] = replace(disks["C"], free=100)
    g.tick()
    assert len(alerts) == 2 and "Low storage" in alerts[-1]
    assert scans == [("C", "threshold")] and not store.monitor("C-id").warned


def test_warning_rearms_only_after_clear_improvement(store, disks, settings):
    g, alerts = monitor_setup(store, disks, settings)
    g.tick()
    w = settings.drives[0]
    m = store.monitor(w.volume)
    f = g.overview()["disks"][0]["history"]["forecast"]
    g.forecast_notice(settings, w, m, f | {"trigger_days": 22}, "12:00")
    assert m.warned
    g.forecast_notice(settings, w, m, f | {"trigger_days": 30}, "12:00")
    assert not m.warned
    g.forecast_notice(settings, w, m, f, "12:00")
    assert len(alerts) == 1
    m.forecast_notified = 0
    g.forecast_notice(settings, w, m, f, "12:00")
    assert len(alerts) == 2


def test_warning_setting_preserves_existing_low_episode(store, disks, settings):
    disks["C"] = replace(disks["C"], free=100)
    g = Guardian(store, lambda: disks)
    g.configure(settings)
    disks["C"] = replace(disks["C"], free=140)
    settings.drives[0].warning_days = 7
    g.configure(settings)
    assert store.monitor("C-id").low
    assert store.settings().drives[0].warning_days == 7


def test_change_in_recent_rate_limits_warnings(store, disks):
    f = series(store, disks["C"], [*range(950, 800, -10), 780, 750, 720])["forecast"]
    assert f["daily"] == 10 and f["recent_daily"] == 30
    assert not f["consistent"] and "accelerated" in f["detail"]


def test_last_large_write_degrades_consistency(store, disks):
    f = series(store, disks["C"], [*range(950, 800, -10), 500])["forecast"]
    assert f["median_error"] == 0 and f["status"] == "projected"
    assert not f["consistent"]


def test_independent_gb_and_percentage_forecasts(store, disks, settings):
    gb = 10**9
    disks["C"] = replace(disks["C"], total=100 * gb, free=30 * gb)
    disks["D"] = replace(disks["D"], total=200 * gb, free=30 * gb)
    settings.drives.append(
        type(settings.drives[0])(
            drive="D", volume="D-id", unit="GB", trigger=20, target=35, warning_days=12
        )
    )
    settings.battery_saver = False
    alerts = []
    g = Guardian(store, lambda: disks, notify=alerts.append)
    g.configure(settings)
    now = time.time()
    for d in disks.values():
        for i in range(1, 10):
            store.sample(replace(d, free=d.free + i * gb), now - i * DAY)
    g.tick()
    a, b = [d["history"]["forecast"] for d in g.overview()["disks"]]
    assert a["trigger_days"] == pytest.approx(20) and b["trigger_days"] == pytest.approx(10)
    assert len(alerts) == 1 and alerts[0].startswith("D:")
    assert not store.monitor("C-id").warned and store.monitor("D-id").warned
