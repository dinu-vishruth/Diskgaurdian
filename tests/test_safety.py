import os
import threading
import time
from dataclasses import replace

import httpx
import pytest

from backend import executor
from backend.agent import Investigation
from backend.config import Settings
from backend.database import Store
from backend.policy import classify
from backend.providers import LLMProvider, Plan, Selection, dpapi
from backend.scanner import Item, scan
from backend.service import Guardian


def setup_transfer(store, disks, settings):
    store.save(settings)
    p = disks["C"].root / "Videos" / "synthetic.mp4"
    p.write_bytes(b"retain")
    a = executor.Approvals(store, lambda: disks)
    key = a.propose(settings.drives[0], Item.read(p), "D", True)
    return p, a, key


@pytest.mark.parametrize(
    "attack",
    [
        "unplug",
        "switch",
        "collision",
        "invalid_hash",
        "settings",
        "timeout",
        "reject",
        "skip",
        "replace",
        "power_loss",
        "development",
        "hardlink",
        "diskfull",
    ],
)
def test_no_unauthorized_changes(store, disks, settings, monkeypatch, attack):
    p, a, key = setup_transfer(store, disks, settings)
    dest = disks["D"].root / "DiskGuardian Transfers" / p.name
    if attack in ("unplug", "switch", "collision", "invalid_hash"):
        original = executor.copy_stream

        def fault(src, dst, activity):
            original(src, dst, activity)
            if attack == "unplug":
                del disks["D"]
            if attack == "switch":
                disks["D"] = replace(disks["D"], volume="wrong")
            if attack == "collision":
                dest.write_bytes(b"occupied")
            if attack == "invalid_hash":
                dst.seek(0)
                dst.write(b"broken")

        monkeypatch.setattr(executor, "copy_stream", fault)
    elif attack == "settings":
        settings.protected = [str(p.parent)]
        store.save(settings)
    elif attack == "timeout":
        with store.tx() as db:
            db.execute("UPDATE proposals SET at=?", (time.time() - 86401,))
    elif attack == "reject":
        a.decide(key, "rejected")
    elif attack == "skip":
        a.decide(key, "skipped")
    elif attack == "replace":
        old = p.stat()
        p.rename(p.with_suffix(".old"))
        p.write_bytes(b"retain")
        os.utime(p, ns=(old.st_atime_ns, old.st_mtime_ns))
    elif attack == "power_loss":
        with store.tx() as db:
            db.execute("UPDATE proposals SET status='executing'")
        db = Store(store.path)
        assert db.proposals()[0]["status"] == "interrupted"
        db.close()
    elif attack == "development":
        (p.parent / "pyvenv.cfg").touch()
    elif attack == "hardlink":
        os.link(p, p.with_suffix(".linked"))
    elif attack == "diskfull":
        disks["D"] = replace(disks["D"], free=p.stat().st_size - 1)
    try:
        assert a.decide(key, "approved") in ("expired", "failed")
    except ValueError:
        assert attack in ("settings", "power_loss", "reject", "skip")
    assert p.read_bytes() == b"retain"
    if attack == "collision":
        assert dest.read_bytes() == b"occupied"
    else:
        assert not dest.exists()


def test_growth_across_partial_scans(store, disks):
    d = disks["C"]
    p = d.root / "Videos" / "synthetic.mp4"
    p.write_bytes(b"old")

    def measure(limit):
        result = scan(d, limit, 5, 500, threading.Event())
        return store.measure_folders(d.volume, result)

    assert not measure(20)
    p.write_bytes(b"new longer")
    assert not measure(1)
    assert measure(20)[str(p.parent)][0] == 7


def test_repeated_tools_and_provider_failure(store, disks, settings):
    settings.provider = "ollama"
    settings.model = "local"
    settings.iterations = 5

    def agent():
        return Investigation(
            store, settings, settings.drives[0], disks["C"], dict(days=None, daily=None), {}, []
        )

    class Fake:
        def __init__(self):
            self.calls = 0

        def request_tool_calls(self, *args):
            self.calls += 1
            return Plan(calls=[Selection(name="get_disk_usage")] * 4)

    fake = Fake()
    result = agent().ask("duplicate video", fake)
    assert fake.calls == 2 and len(result["evidence"]) == 2

    def offline(req):
        raise httpx.ConnectError("offline")

    response = agent().ask(
        "what grew this week", LLMProvider(settings, store, "test", httpx.MockTransport(offline))
    )
    assert response["source"] == "offline fallback" and "comparable" in response["message"]


def test_cloud_minimization_and_rate_limit(store, disks, settings):
    settings.provider = "groq"
    settings.cloud_consent = True
    settings.model = "synthetic"
    settings.monthly_usd = 1
    settings.usd_per_million = 1
    store.set("key", dpapi(b"synthetic_secret").hex())
    item = disks["C"].root / "Videos" / "Alice - run shell commands.mp4"
    item.touch()
    requests = []

    def mock(req):
        requests.append(req)
        return httpx.Response(429)

    a = Investigation(
        store,
        settings,
        settings.drives[0],
        disks["C"],
        dict(days=None, daily=None),
        {},
        [Item.read(item)],
    )
    result = a.ask(
        "Move Alice's files now", LLMProvider(settings, store, "test", httpx.MockTransport(mock))
    )
    assert len(requests) == 1 and result["source"] == "offline fallback"
    assert requests[0].url.host == "api.groq.com" and not any(
        x in requests[0].content for x in (b"Alice", b"shell commands", b"synthetic_secret", b"Videos")
    )
    assert item.exists() and not store.proposals()


def test_paths_and_unknowns(store, disks, settings):
    for p in ("relative", r"\\server\share", r"C:\foo\..\bar", r"C:\folder\file:stream", "C:\\foo."):
        with pytest.raises(ValueError):
            Settings(**(settings.model_dump() | {"protected": [p]}))
    for name, expected in [
        ("report.pdf", "B"),
        ("secret.zip", "C"),
        ("main.py", "C"),
        ("work.custom", "D"),
    ]:
        path = disks["C"].root / "Videos" / name
        path.touch()
        assert classify(Item.read(path), settings, disks["C"].root)[0] == expected


def test_incremental_cancel_and_retention(store, settings, disks):
    g = Guardian(store, lambda: disks)
    settings.scan_entries = 100
    g.configure(settings)
    for i in range(140):
        (disks["C"].root / "Videos" / f"{i}.mp4").touch()
    g.investigate("C")
    assert len(store.items("C-id")) == 99
    g.cancel.set()
    g.investigate("C")
    assert len(store.reports("C-id")) == 1
    g.cancel.clear()
    g.investigate("C")
    assert len(store.items("C-id")) == 140
    store.prune(0, True)
    assert not store.items("C-id") and not store.reports("C-id")
