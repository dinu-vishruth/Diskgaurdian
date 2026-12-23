from dataclasses import replace
from itertools import combinations
from pathlib import Path
from random import Random

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.planner import PreviewRequest, QueueRequest, selection
from backend.scanner import Item
from backend.service import Guardian


def test_matches_exhaustive_optimum():
    rng = Random(171)
    for _ in range(200):
        sizes = [rng.randrange(1, 80) for _ in range(rng.randrange(0, 10))]
        need = rng.randrange(0, 300)
        budget = rng.randrange(0, 300)

        def score(indices):
            value = sum(sizes[i] for i in indices)
            if value > budget:
                return (2,)
            if value >= need:
                return (0, len(indices), value - need, indices)
            return (1, -value, len(indices), indices)

        expected = min(
            (ids for n in range(len(sizes) + 1) for ids in combinations(range(len(sizes)), n)), key=score
        )
        assert selection(sizes, need, budget) == expected
    assert selection([90, 60, 40], 100, 100) == (1, 2)
    assert selection([105, 60, 40], 100, 105) == (0,)
    assert len(selection([1] * 24, 20, 21)) == 20
    with pytest.raises(ValueError):
        selection([1] * 25, 20, 21)


@pytest.fixture
def service(store, disks, settings):
    disks["C"] = replace(disks["C"], free=100)
    disks["D"] = replace(disks["D"], free=201)
    # Retain 100 bytes plus one byte above D's own inclusive trigger.
    settings.drives.append(
        settings.drives[0].model_copy(
            update={"drive": "D", "volume": "D-id", "destination": None, "destination_volume": None}
        )
    )
    for name, n in (
        ("large.mp4", 90),
        ("medium.mp4", 60),
        ("small.mp4", 40),
        ("private.key", 15),
        ("opaque.dat", 1),
    ):
        (disks["C"].root / "Videos" / name).write_bytes(b"X" * n)
    g = Guardian(store, lambda: disks)
    g.configure(settings)
    g.investigate("C")
    return g


REQUEST = PreviewRequest(drive="C", target="D", target_volume="D-id")


def chosen(plan):
    return QueueRequest(id=plan.id, identities=[x.identity for x in plan.choices if x.suggested])


def test_preview_queue_and_individual_approval(service, disks):
    g = service
    with TestClient(
        create_app(g, "secret", 9999), base_url="http://127.0.0.1:9999", headers={"X-Guardian": "secret"}
    ) as client:
        assert (
            client.post(
                "/api/plans", json=REQUEST.model_dump(), headers={"X-Guardian": "missing"}
            ).status_code
            == 403
        )
        plan = client.post("/api/plans", json=REQUEST.model_dump()).json()
        assert plan["suggested_bytes"] == plan["gap"] == plan["budget"] == 100
        assert plan["excluded"] == {"Protected": 1, "Unknown": 1}
        assert not client.get("/api/proposals").json()
        assert not list(disks["D"].root.iterdir())
        ids = [x["identity"] for x in plan["choices"] if x["suggested"]]
        data = {"id": plan["id"], "identities": ids}
        result = client.post("/api/plans/queue", json=data).json()
        assert result["estimated_bytes"] == 100 and len(result["ids"]) == 2
        assert client.post("/api/plans/queue", json=data).status_code == 409
        assert all(x["status"] == "pending" and x["plan_id"] == plan["id"] for x in g.store.proposals())
        assert not list(disks["D"].root.iterdir())
        before = g.planner.preview(REQUEST)
        assert before.reserved == 100 and before.budget == 0 and before.shortfall == 100
        assert g.approvals.decide(result["ids"][0], "approved") == "verified"
        assert len(g.store.pending()) == 1
        assert (disks["C"].root / "Videos" / "small.mp4").exists()


@pytest.mark.parametrize(
    "case",
    [
        "tampered",
        "duplicate",
        "expired",
        "rescan",
        "disconnected",
        "settings",
        "changed",
        "budget",
        "capacity",
        "reused",
        "already_healthy",
        "existing_name",
    ],
)
def test_no_partial_queue(service, disks, case, monkeypatch):
    g = service
    plan = g.planner.preview(REQUEST)
    req = chosen(plan)
    if case == "tampered":
        req.identities[1] = "12:15"
    if case == "duplicate":
        req.identities[1] = req.identities[0]
    if case == "expired":
        g.planner.snapshots[req.id] = replace(g.planner.snapshots[req.id], deadline=0)
    if case == "rescan":
        g.investigate("C")
    if case == "disconnected":
        del disks["D"]
    if case == "settings":
        g.configure(g.store.settings())
    if case == "changed":
        (disks["C"].root / "Videos" / "small.mp4").write_bytes(b"changed")
    if case == "budget":
        req.identities = [x.identity for x in plan.choices]
    if case == "capacity":
        disks["D"] = replace(disks["D"], free=200)
    if case == "reused":
        disks["D"] = replace(disks["D"], volume="other")
    if case == "already_healthy":
        disks["C"] = replace(disks["C"], free=200)
    if case == "existing_name":
        dest = disks["D"].root / "DiskGuardian Transfers"
        dest.mkdir()
        (dest / "small.mp4").touch()
    with pytest.raises(ValueError):
        g.planner.queue(req)
    assert g.store.proposals() == []
    assert not g.store.rows("SELECT * FROM events WHERE kind='proposal'")
    assert len(list((disks["C"].root / "Videos").iterdir())) == 5


def test_decisions_reservations_and_shortfall(service, disks):
    g = service
    watch = g.store.settings().drives[0]
    folder = disks["C"].root / "Videos"

    def propose(name):
        return g.approvals.propose(watch, Item.read(folder / name), "D", False)

    key = propose("large.mp4")
    with pytest.raises(ValueError):
        propose("medium.mp4")
    g.approvals.decide(key, "rejected")
    disks["D"] = replace(disks["D"], free=200)
    plan = g.planner.preview(REQUEST)
    assert plan.shortfall == 40 and plan.suggested_bytes == 60
    assert {Path(x.path).name for x in plan.choices} == {"medium.mp4", "small.mp4"}
    disks["C"] = replace(disks["C"], free=201)
    met = g.planner.preview(REQUEST)
    assert not met.choices and met.gap == 0


def test_conflicts_and_unconfigured_guard(service, disks, tmp_path):
    g = service
    folder = disks["C"].root / "Videos"
    d = disks["D"].root / "DiskGuardian Transfers"
    d.mkdir()
    (d / "medium.mp4").touch()
    (folder / "small.mp4").rename(folder / "different.mp4")
    Path(str(folder / "large.mp4") + ":ads").write_bytes(b"extra")
    assert not g.planner.preview(REQUEST).choices
    with pytest.raises(ValueError):
        g.planner.preview(REQUEST.model_copy(update={"target": "C", "target_volume": "C-id"}))
    g.store.set("settings", None)
    with pytest.raises(ValueError):
        g.planner.preview(REQUEST)


def test_planning_rejects_reassigned_preference(service, disks):
    disks["D"] = replace(disks["D"], volume="swapped")
    with pytest.raises(ValueError, match="Preferred"):
        service.planner.preview(PreviewRequest(drive="C", target="D", target_volume="swapped"))


def test_agent_reports_gap_without_grant(service):
    with TestClient(
        create_app(service, "secret", 9999),
        base_url="http://127.0.0.1:9999",
        headers={"X-Guardian": "secret"},
    ) as client:
        answer = client.post(
            "/api/ask", json={"drive": "C", "text": "Help me meet my recovery target"}
        ).json()
        rows = {e["name"]: dict(e["rows"]) for e in answer["evidence"]}
        assert rows["estimate_action_impact"]["Gap to your recovery target"] == 100
        assert not service.store.pending() and not service.planner.snapshots


def test_rollback_does_not_publish_phantom_proposals(service, disks, caplog):
    import json
    import logging

    caplog.set_level(logging.INFO, logger="diskguardian")
    plan = service.planner.preview(REQUEST)
    (disks["C"].root / "Videos" / "small.mp4").write_bytes(b"changed")
    with pytest.raises(ValueError):
        service.planner.queue(chosen(plan))
    kinds = [
        json.loads(record.getMessage())["kind"]
        for record in caplog.records
        if record.name == "diskguardian"
    ]
    assert kinds == ["plan_preview", "plan_invalidated"]
