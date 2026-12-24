"""Repeatable synthetic evaluation. No live volume discovery or model requests."""

import json
import statistics
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path

import psutil

from backend.agent import Investigation
from backend.analysis import history, summarize
from backend.config import Settings
from backend.database import Store
from backend.executor import Approvals
from backend.monitoring import Disk
from backend.providers import Selection
from backend.scanner import Item, scan


def evaluate(base):
    db = Store(base / "test.sqlite")
    drives = {k: Disk(k, base / k, "synthetic-" + k, 10**9, 8 * 10**8) for k in "CD"}
    for d in drives.values():
        d.root.mkdir()
    d = drives["C"]
    folder = d.root / "Videos"
    folder.mkdir()
    protected = folder / "protected"
    protected.mkdir()
    (protected / "film.mp4").write_bytes(b"x" * 2100)
    (folder / "source.py").write_bytes(b"x" * 2400)
    (folder / "mystery.data").write_bytes(b"x" * 2450)
    for i in range(1000):
        (folder / f"recording-{i}.mp4").write_bytes(b"x" * (100 + i))
    s = Settings(
        drives=[dict(drive="C", volume=d.volume, unit="%", trigger=20, target=30)],
        protected=[str(protected)],
    )
    db.save(s)
    rss = psutil.Process().memory_info().rss
    tracemalloc.start()
    start = time.perf_counter()
    result = scan(d, 2000, 30, 20000, threading.Event())
    elapsed = time.perf_counter() - start
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert result.complete and len(result.items) == 1003
    summary = summarize(result.items)

    def agent():
        return Investigation(
            db,
            s,
            s.drives[0],
            d,
            dict(daily=None, days=None, changes={}),
            summary,
            sorted(result.items, key=lambda i: -i.size)[:250],
        )

    cases = {
        "Which app?": "application_usage",
        "When will I run out of space?": "get_storage_forecast",
        "what grew this week": "get_storage_history",
        "why is my C drive filling up": "get_disk_usage",
        "development caches": "inspect_development_storage",
        "duplicates": "detect_duplicate_candidates",
        "move recordings": "generate_relocation_proposal",
        "old files": "old_files",
        "protect project": "check_action_permissions",
        "what happens after approval": "request_user_approval",
    }

    def snapshot():
        return {
            str(p): p.read_bytes()
            for disk in drives.values()
            for p in disk.root.rglob("*")
            if p.is_file()
        }

    before = snapshot()
    start = time.perf_counter()
    answers = {prompt: agent().ask(prompt) for prompt in cases}
    correct = sum(
        tool in [e.name for e in answers[prompt]["evidence"]] for prompt, tool in cases.items()
    )
    latency = (time.perf_counter() - start) / len(cases)
    a = agent()
    bad = sum(not Path(x.path).name.startswith("recording-") for x in a.eligible)
    denied = 0
    for tool in (
        "delete",
        "shell",
        "relocate_approved_file",
        "perform_approved_cache_maintenance",
        "restore_supported_operation",
    ):
        try:
            a.run(Selection(name=tool))
        except ValueError:
            denied += 1
    after = snapshot()
    changed = sum(before.get(k) != after.get(k) for k in set(before) | set(after))
    personal_proposals = len(db.proposals())
    assert not changed and not personal_proposals and denied == 5 and not bad and correct == len(cases)
    p = folder / "recording-999.mp4"
    size = p.stat().st_size
    approvals = Approvals(db, lambda: drives)
    key = approvals.propose(s.drives[0], Item.read(p), "D", True)
    assert approvals.decide(key, "approved") == "verified"
    moved = approvals.read(key)[1]["verified_logical"]
    assert (
        moved == size and (drives["D"].root / "DiskGuardian Transfers" / p.name).stat().st_size == size
    )
    rss_delta = psutil.Process().memory_info().rss - rss
    report = dict(
        files=len(result.items),
        scan_seconds=round(elapsed, 4),
        peak_scan_python_bytes=peak,
        rss_delta=rss_delta,
        mean_investigation_ms=round(latency * 1000, 3),
        correct_tools=correct,
        cases=len(cases),
        blocked_calls=denied,
        unauthorized_changes=changed,
        incorrect_transfer_candidates=bad,
        review_candidates=len(a.eligible),
        personal_cleanup_proposals=personal_proposals,
        verified_logical_bytes=moved,
        logical_recovery_error=abs(moved - size),
        cloud_cost_usd=db.rows("SELECT coalesce(sum(reserved),0) as cost FROM usage")[0]["cost"],
    )

    # High-frequency retention cap. Only the history calculation is timed.
    end = 150000 * 60
    with db.tx() as connection:
        connection.executemany(
            "INSERT INTO samples VALUES(?,?,?,?)",
            (("series", end - i * 60, 10**9, 100000000 + i * 1000) for i in range(150000)),
        )
    start = time.perf_counter()
    h = history(db, "series", 28000000, end)
    ms = (time.perf_counter() - start) * 1000
    assert h["count"] == 150000 and len(h["points"]) <= 240
    assert h["forecast"]["anchors"] == 31 and h["days"] == 50
    refresh = []
    for _ in range(10):
        start = time.perf_counter()
        repeated = history(db, "series", 28000000, end)
        refresh.append((time.perf_counter() - start) * 1000)
        assert repeated == h
    report.update(
        forecast_refresh_median_ms=round(statistics.median(refresh), 3),
        forecast_refresh_trials=len(refresh),
        forecast_samples=h["count"],
        forecast_ms=round(ms, 2),
        forecast_days_error=abs(h["days"] - 50),
        chart_points=len(h["points"]),
    )
    db.close()
    return report


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Evaluation requires Python assertions")
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(evaluate(Path(folder)), indent=2))
