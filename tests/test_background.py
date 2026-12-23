import ctypes
import threading
import time
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.background import Acknowledge, Pause, next_check
from backend.database import Store, uid
from backend.desktop import PBT_APMRESUMEAUTOMATIC, WM_POWERBROADCAST, Tray, menu_entries
from backend.service import Guardian


@pytest.fixture
def monitor(store, disks, settings):
    settings.battery_saver = False
    disks["C"] = replace(disks["C"], free=100)
    g = Guardian(store, lambda: disks)
    g.configure(settings)
    return g


@pytest.fixture
def client(monitor):
    with TestClient(
        create_app(monitor, "token", 8123),
        base_url="http://127.0.0.1:8123",
        headers={"X-Guardian": "token"},
    ) as c:
        yield c


def test_check_samples_only(monitor, store, client, monkeypatch):
    def denied(*args, **kwargs):
        pytest.fail("capacity check started expensive work")

    monkeypatch.setattr(monitor, "investigate", denied)
    monkeypatch.setattr(monitor.maintenance, "automatic", denied)
    monkeypatch.setattr(monitor, "notify", denied)
    result = client.post("/api/background/check", json={})
    assert result.status_code == 200 and result.json()["last_check"]
    assert len(store.rows("SELECT * FROM samples")) == 2
    assert not store.reports("C-id") and not store.monitor("C-id").notified
    with monitor.gate():
        assert client.post("/api/background/check", json={}).status_code == 409
        assert (
            client.post("/api/background/pause", json=dict(target="alerts", minutes=1)).status_code
            == 409
        )


@pytest.mark.parametrize("bad", [True, False, 1.5, "30", 1441, -1, None])
def test_strict_pauses(client, bad):
    assert (
        client.post("/api/background/pause", json=dict(target="scans", minutes=bad)).status_code == 422
    )


def test_background_session_and_preconditions(monitor, client, settings, store):
    for endpoint, body in [
        ("check", {}),
        ("pause", dict(target="alerts", minutes=1)),
        ("read", dict(ids=[uid()])),
    ]:
        assert (
            client.post(
                "/api/background/" + endpoint, json=body, headers={"Origin": "https://example.invalid"}
            ).status_code
            == 403
        )
    assert client.get("/api/background", headers={"X-Guardian": "bad"}).status_code == 403
    settings.monitoring = False
    monitor.configure(settings)
    assert client.get("/api/background").json()["mode"] == "manual"
    assert client.post("/api/background/pause", json=dict(target="scans", minutes=1)).status_code == 409
    assert client.post("/api/background/check", json={}).status_code == 200
    store.set("settings", None)
    assert client.get("/api/background").json()["mode"] == "preview"
    assert client.post("/api/background/check", json={}).status_code == 409
    assert client.post("/api/background/pause", json=dict(target="alerts", minutes=1)).status_code == 409


def test_scheduled_pause_survives_restart_and_expires(monitor, store, disks, settings, monkeypatch):
    settings.daily = "00:00"
    settings.auto_index_cleanup = True
    monitor.configure(settings)
    before = store.get("settings_version")
    monitor.background.pause(Pause(target="scans", minutes=60))
    other = Store(store.path)
    try:
        g = Guardian(other, lambda: disks)
        calls = []
        monkeypatch.setattr(g.maintenance, "automatic", lambda *args: calls.append(True))
        g.tick()
        assert not calls and not other.reports("C-id")
        assert g.background.status().scans_until > time.time()
        assert other.monitor("C-id").notified
        other.set("pause:scans", time.time() - 1)
        g.tick()
        g.tick()
        assert calls == [True] and len(other.reports("C-id")) == 1
        assert not g.background.status().scans_until
        assert other.get("settings_version") == before and other.settings() == settings
    finally:
        other.close()


def test_alert_timer_does_not_pause_scans_or_burn_cooldown(monitor, client, store):
    def pause(minutes):
        return client.post("/api/background/pause", json=dict(target="alerts", minutes=minutes)).json()

    assert pause(60)["alerts_until"]
    monitor.tick()
    assert store.reports("C-id") and not store.monitor("C-id").notified
    assert not pause(0)["alerts_until"]
    monitor.tick()
    monitor.tick()
    alerts = client.get("/api/background").json()["alerts"]
    assert len(alerts) == 1 and alerts[0]["free"] == alerts[0]["trigger"] == 100
    assert alerts[0]["delivery"] == "history"


def test_muted_forecast_rearms(monitor, settings, store):
    w = settings.drives[0]
    w.warning_days = 3
    m = store.monitor(w.volume)
    m.low = False
    forecast = dict(
        trigger_days=2, consistent=True, status="projected", daily=12, anchors=7, trigger=100, free=124
    )
    monitor.background.pause(Pause(target="alerts", minutes=60))
    monitor.forecast_notice(settings, w, m, forecast, "12:00")
    assert not m.warned
    monitor.background.pause(Pause(target="alerts", minutes=0))
    monitor.forecast_notice(settings, w, m, forecast, "12:00")
    assert m.warned and monitor.background.alerts()[0].trigger == 100


@pytest.mark.parametrize(
    "outcome,expected",
    [(True, "submitted"), (False, "failed"), (None, "unknown"), ("exception", "failed")],
)
def test_shell_failure_isolated(monitor, store, outcome, expected):
    def notify(message):
        assert message.startswith("C: Low storage.")
        if outcome == "exception":
            raise OSError("private data")
        return outcome

    monitor.notify = notify
    monitor.tick()
    assert monitor.background.alerts()[0].delivery == expected
    assert store.reports("C-id") and "private data" not in str(store.rows("SELECT * FROM events"))


def test_inbox_bounded_acknowledges_only_seen_ids(monitor, client, store):
    for i in range(60):
        store.event("notification", uid(), drive="C", message=str(i))
    alerts = client.get("/api/background").json()["alerts"]
    assert len(alerts) == 50 and alerts[0]["message"] == "59"
    new = uid()
    store.event("notification", new, drive="D", message="new")
    result = client.post("/api/background/read", json={"ids": [x["id"] for x in alerts]})
    assert [x["id"] for x in result.json()["alerts"] if x["unread"]] == [new]
    assert client.post("/api/background/read", json={"ids": [uid()]}).status_code == 409
    monitor.background.acknowledge(Acknowledge(ids=[new]))
    assert not any(x.unread for x in monitor.background.status().alerts)
    assert client.post("/api/forget", json={}).is_success
    assert not store.get("alerts_seen") and not monitor.background.alerts()


def test_battery_and_reconnect(monitor, disks, settings, monkeypatch, store):
    settings.battery_saver = True
    monitor.configure(settings)
    battery = SimpleNamespace(power_plugged=False)
    monkeypatch.setattr("backend.service.psutil.sensors_battery", lambda: battery)
    monitor.tick()
    assert monitor.background.status().battery_hold and not store.reports("C-id")
    disk = disks.pop("C")
    battery.power_plugged = True
    monitor.tick()
    assert store.monitor("C-id").state == "ERROR"
    disks["C"] = disk
    monitor.tick()
    assert not monitor.background.status().battery_hold and store.reports("C-id")


def test_per_drive_failure_does_not_starve_other_drives(monitor, settings, monkeypatch):
    settings.drives.append(
        settings.drives[0].model_copy(
            update=dict(drive="D", volume="D-id", destination=None, destination_volume=None)
        )
    )
    settings.daily = "00:00"
    monitor.configure(settings)
    calls = []

    def investigate(drive, reason):
        calls.append(drive)
        if drive == "C":
            raise OSError()

    monkeypatch.setattr(monitor, "investigate", investigate)
    monitor.tick()
    assert calls == ["C", "D"]


def test_daily_deadline_rollover(settings):
    settings.interval = 1440
    settings.daily = "08:30"
    now = datetime(2026, 2, 1, 19, 30).timestamp()
    assert next_check(settings, now) == datetime(2026, 2, 2, 8, 30).timestamp()
    settings.interval = 1
    assert next_check(settings, now) == now + 60
    settings.monitoring = False
    assert next_check(settings, now) is None and next_check(None, now) is None


def test_tray_commands(monitor, settings, store):
    assert menu_entries(None, None) == [("open", "Open DiskGuardian AI")]
    tray = object.__new__(Tray)
    tray.enabled = True
    tray.guardian = monitor
    errors = []
    tray.notify = errors.append
    for target in ("scans", "alerts"):
        tray.command("pause_" + target)
        assert "resume_" + target in dict(menu_entries(settings, monitor.background))
        tray.command("resume_" + target)
        assert not monitor.background.until(target)
    tray.command("check")
    tray.command("delete")
    assert len(errors) == 1 and not store.reports("C-id")
    assert not store.pending()


def test_hidden_native_window_and_shell_restart(monitor, monkeypatch):
    # Exercise the real hidden message pump with a stubbed shell. Never add a desktop icon.
    changes = []
    signal = threading.Event()

    def shell(action, icon):
        changes.append(action)
        signal.set()
        return 1

    monkeypatch.setattr(ctypes.windll.shell32, "Shell_NotifyIconW", shell)
    tray = Tray(lambda: None, monitor, enabled=False)
    monitor.background.tray = tray
    try:
        assert tray.ready.wait(3) and tray.hwnd and not tray.visible
        monitor.wake.clear()
        user = ctypes.windll.user32
        hwnd = ctypes.c_void_p(tray.hwnd)
        user.PostMessageW(hwnd, WM_POWERBROADCAST, PBT_APMRESUMEAUTOMATIC, 0)
        assert monitor.wake.wait(2)
        tray.show(True)
        assert signal.wait(2) and changes == [0]
        signal.clear()
        user.PostMessageW(hwnd, user.RegisterWindowMessageW("TaskbarCreated"), 0, 0)
        assert signal.wait(2) and changes == [0, 0]
        signal.clear()
        tray.show(False)
        assert signal.wait(2) and changes[-1] == 2
    finally:
        tray.close()
    assert not tray.thread.is_alive()


def test_popup_uses_returned_selection_only(monkeypatch):
    from backend.desktop import popup

    user = ctypes.windll.user32
    selected = []

    def choose(menu, flags, *args):
        selected.append((flags, user.GetMenuItemCount(menu)))
        return 2

    monkeypatch.setattr(user, "GetCursorPos", lambda *args: 1)
    monkeypatch.setattr(user, "SetForegroundWindow", lambda *args: 1)
    monkeypatch.setattr(user, "PostMessageW", lambda *args: 1)
    monkeypatch.setattr(user, "TrackPopupMenu", choose)
    entries = [("open", "Open"), ("check", "Check")]
    assert popup(None, entries) == "check"
    assert selected == [(0x182, 2)]
    monkeypatch.setattr(user, "TrackPopupMenu", lambda *args: 0)
    assert popup(None, entries) is None


def test_legacy_notice_keeps_delivery_unknown_and_history_private(monitor, store):
    store.event("notification", drive="C", message="Low storage", other="private")
    old = monitor.background.status().alerts[0]
    assert old.delivery == "unknown" and not old.unread
    assert "private" not in old.model_dump_json()


def test_scheduler_wake_and_shutdown(monitor, monkeypatch):
    calls = []
    monitor.wake.clear()

    def tick():
        calls.append(1)
        if len(calls) == 1:
            monitor.wake.set()
        else:
            monitor.stop.set()
            monitor.wake.set()

    monkeypatch.setattr(monitor, "tick", tick)
    monitor.loop()
    assert calls == [1, 1] and monitor.background.due is None


def test_live_tray_setting_and_startup_callback(monitor, settings):
    toggles = []
    startup = []
    monitor.background.tray = SimpleNamespace(show=toggles.append, visible=False)
    monitor.startup = startup.append
    settings.tray = False
    settings.startup = True
    monitor.configure(settings)
    assert monitor.background.status().tray == "off"
    settings.tray = True
    monitor.configure(settings)
    assert toggles == [False, True] and startup == [True]
    assert monitor.background.status().tray == "unavailable"
