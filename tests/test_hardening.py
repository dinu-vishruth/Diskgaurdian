from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.analysis import history
from backend.api import create_app
from backend.database import Store
from backend.service import Guardian


@pytest.fixture
def client(store, settings, disks, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("home")
    (web / "debug.txt").write_text("local-only")
    g = Guardian(store, lambda: disks)
    g.configure(settings)
    with TestClient(
        create_app(g, "token", 8123, web),
        base_url="http://127.0.0.1:8123",
        headers={"X-Guardian": "token"},
    ) as c:
        yield c


@pytest.mark.parametrize(
    "body",
    [
        b'{"action":true,"action":false}',
        b'{"outer":{"x":1,"\\u0078":2}}',
        b'{"score":NaN}',
        b'{"value":1e999}',
        b'{"value":"\\ud800"}',
        b'{"x":',
        b'{"x":"\xff"}',
        b'{"x":' + b"[" * 1600 + b"0" + b"]" * 1600 + b"}",
        b'{"x":"' + b"x" * 65536 + b'"}',
    ],
    ids=[
        "duplicate",
        "nested",
        "nan",
        "infinite",
        "surrogate",
        "incomplete",
        "encoding",
        "depth",
        "oversize",
    ],
)
def test_rejected_commands_do_not_change_history(client, store, body):
    before = store.db.total_changes
    result = client.post("/api/forget", content=body, headers={"Content-Type": "application/json"})
    assert result.status_code == 400
    assert result.headers["cache-control"] == "no-store"
    assert store.db.total_changes == before


@pytest.mark.parametrize("path", ["quit", "cancel", "forget", "chat/clear", "background/check"])
def test_empty_commands_require_empty_object(client, path, store):
    before = store.db.total_changes
    result = client.post("/api/" + path, json={"private-marker": True})
    assert result.status_code == 422 and "private-marker" not in result.text
    assert store.db.total_changes == before


@pytest.mark.parametrize(
    "header,value",
    [
        ("host", "127.0.0.1:8123"),
        ("origin", "http://127.0.0.1:8123"),
        ("x-guardian", "token"),
        ("sec-fetch-site", "same-origin"),
    ],
)
def test_ambiguous_headers_rejected(client, header, value):
    result = client.get("/api/overview", headers=[(header, value), (header, value)])
    assert result.status_code == 403
    assert "frame-ancestors 'none'" in result.headers["content-security-policy"]


def test_private_files_and_parameters(client):
    assert client.get("/", headers={"x-guardian": ""}).text == "home"
    assert client.get("/debug.txt").status_code == 404
    assert client.get("/api/files?drive=C&drive=D").status_code == 400
    assert client.post("/api/quit", json={}, headers={"content-encoding": "gzip"}).status_code == 400
    assert client.post("/api/credential", json={"key": {"private-marker": 42}}).status_code == 422


@pytest.mark.parametrize(
    "field",
    [
        "monitoring",
        "tray",
        "battery_saver",
        "notifications",
        "cloud_consent",
        "startup",
        "auto_index_cleanup",
    ],
)
def test_boolean_settings_require_real_booleans(client, settings, field):
    assert client.post("/api/settings", json=settings.model_dump() | {field: "true"}).status_code == 422


def test_cached_chart_is_isolated_and_keeps_live_forecast(store, disks):
    d = disks["C"]
    for n in range(10):
        store.sample(replace(d, free=590 - 10 * n), n * 86400)
    end = 9 * 86400
    first = history(store, d.volume, 100, end, disk=d)
    first["points"][0]["free"] = 0
    live = history(store, d.volume, 150, end, disk=replace(d, free=400))
    assert live["points"][0]["free"] == 590
    assert live["forecast"]["free"] == 400 and live["forecast"]["trigger"] == 150
    assert history(store, d.volume, 100, end + 2 * 86400, disk=d)["forecast"]["status"] == "stale"
    store.sample(replace(d, total=2000), end + 1)
    assert history(store, d.volume, 100, end + 1)["count"] == 1
    store.prune(0, True)
    assert not store.series and not history(store, d.volume, 100, end + 1)["points"]


def test_cache_invalidates_on_other_connection_and_rollback(store, disks):
    d = disks["C"]
    store.sample(d, 100)
    assert history(store, d.volume, 100, 100)["count"] == 1
    other = Store(store.path)
    try:
        other.sample(d, 50)
        assert history(store, d.volume, 100, 100)["count"] == 2
    finally:
        other.close()
    with pytest.raises(RuntimeError), store.tx():
        store.sample(d, 25)
        assert history(store, d.volume, 100, 100)["count"] == 3
        raise RuntimeError("rollback")
    assert history(store, d.volume, 100, 100)["count"] == 2


def test_no_repeated_series_scan_and_bounded_cache(store, disks):
    d = disks["C"]
    for i in range(30):
        store.sample(replace(d, volume=str(i)), 1234)
    for i in range(30):
        history(store, str(i), 100, 1234)
    assert len(store.series) == 26
    queries = []
    store.db.set_trace_callback(queries.append)
    history(store, "29", 100, 1234)
    assert queries and not any("count(*)" in q or "total!=" in q for q in queries)
