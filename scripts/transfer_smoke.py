"""End-to-end test of the actual NTFS executor, strictly inside new disposable directories."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path


def run():
    if not __debug__:
        raise RuntimeError("Use a Python interpreter with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-parent", type=Path)
    parser.add_argument("--destination-parent", type=Path)
    args = parser.parse_args()
    if bool(args.source_parent) != bool(args.destination_parent):
        parser.error("Supply both local test directories, or neither")
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from backend.config import Settings, Watch
    from backend.database import Store, uid
    from backend.dialog import Ask, SaveSearch
    from backend.duplicates import CompareRequest, compare_pair
    from backend.folders import FolderRef, FolderRequest, browse
    from backend.insights import insights
    from backend.monitoring import Disk, discover
    from backend.partials import PartialDecision, ReviewPartial
    from backend.planner import PreviewRequest, QueueRequest
    from backend.recovery import InspectRequest, inspect_transfer
    from backend.scanner import Item, check_path
    from backend.service import Guardian
    from backend.transfers import Journal

    with ExitStack() as stack:
        roots = []
        volumes = discover()
        for parent in (args.source_parent, args.destination_parent):
            parent = parent or Path(tempfile.gettempdir())
            entry = volumes.get(parent.drive[:1].upper())
            if not entry or entry.fs.upper() != "NTFS" or not parent.is_absolute():
                raise ValueError("Use existing local NTFS test directories")
            check_path(entry.root, parent)
            if not parent.is_dir():
                raise ValueError("Test directories must already exist")
            if (
                roots
                and args.destination_parent
                and os.lstat(roots[0]).st_dev == os.lstat(parent).st_dev
            ):
                raise ValueError("Two-volume test requires distinct NTFS volumes")
            temporary = stack.enter_context(
                tempfile.TemporaryDirectory(prefix="DiskGuardian-Test-", dir=parent)
            )
            roots.append(Path(temporary).resolve(strict=True))
        # Synthetic capacities and labels isolate the test from user thresholds.
        # Only these generated subdirectories are visible to the test application.
        a, b = roots
        drives = {
            "C": Disk("C", a, "test-source", 10**8, 10**7),
            "D": Disk("D", b, "test-target", 10**8, 8 * 10**7),
        }
        profile = a / "profile"
        profile.mkdir()
        store = Store(profile / "data.sqlite")
        stack.callback(store.close)
        g = Guardian(store, lambda: drives)
        g.configure(
            Settings(
                drives=[Watch(drive="C", volume="test-source", unit="%", trigger=5, target=11)],
                monitoring=False,
            )
        )
        g.background.check()
        status = g.background.status()
        assert status.mode == "manual" and status.last_check and status.next_check is None
        assert not store.reports("test-source") and not status.alerts
        # Daily readings on the isolated synthetic volume, with no file investigation yet.

        now = time.time()
        for day in range(1, 9):
            store.sample(Disk("C", a, "test-source", 10**8, 10**7 + day * 10**6), now - day * 86400)
        f = g.overview()["disks"][0]["history"]["forecast"]
        assert f["consistent"] and abs(f["trigger_days"] - 5) < 0.01
        answer = g.chat.ask(Ask(drive="C", text="When will I run out of space?"))
        assert "10.0 days" in answer.message and answer.inference.rounds == 0
        source = a / "Videos" / "synthetic.mp4"
        source.parent.mkdir()
        content = os.urandom(1024 * 1024)
        with source.open("xb") as f:
            f.write(content)
        g.investigate("C")
        turn = g.chat.ask(Ask(drive="C", text="Show the largest videos"))
        assert turn.source == "offline" and turn.evidence[0].rows == [(str(source), len(content))]
        follow = g.chat.ask(Ask(drive="C", text="Can I move those?", previous=turn.id))
        assert follow.contextual and not store.proposals()
        saved = g.chat.save(SaveSearch(drive="C", turn=turn.id, title="Synthetic videos"))
        g.chat.clear()
        assert g.chat.ask(Ask(drive="C", search=saved["id"])).evidence[0].rows == turn.evidence[0].rows
        plan = g.planner.preview(PreviewRequest(drive="C", target="D", target_volume="test-target"))
        assert len(plan.choices) == 1 and plan.choices[0].path == str(source)
        assert plan.suggested_bytes == len(content) and plan.shortfall == 0
        queued = g.planner.queue(QueueRequest(id=plan.id, identities=[plan.choices[0].identity]))
        (key,) = queued.ids
        destination = b / "DiskGuardian Transfers" / source.name
        assert source.is_file() and not destination.exists()
        assert g.approvals.decide(key, "approved") == "verified"
        assert not source.exists() and destination.read_bytes() == content
        assert (
            inspect_transfer(g.approvals, InspectRequest(id=key, verify=True)).verification == "verified"
        )
        reverse = g.approvals.restore_supported_operation(key)
        assert destination.is_file() and not source.exists()
        assert g.approvals.decide(reverse, "approved") == "verified"
        assert not destination.exists() and source.read_bytes() == content
        # Confirm the packaged scanner and native read-only comparison on the synthetic return.
        twin = source.with_name("twin.mp4")
        with twin.open("xb") as f:
            f.write(content)
        g.investigate("C")
        report = store.reports("test-source", 1)[0]["id"]
        index = insights(store, store.settings(), drives["C"], report)
        group = next(group for group in index.groups if group.size == len(content))
        assert {f.path for f in group.files} == {str(source), str(twin)}
        pair = CompareRequest(
            drive="C", report=report, identities=tuple(x.identity for x in group.files), consent=True
        )
        assert compare_pair(g, pair).outcome == "identical"
        assert g.refresh("C", pair.identities[0], report)["refreshed"]
        assert source.read_bytes() == twin.read_bytes() == content
        root = FolderRef(report=store.reports("test-source", 1)[0]["id"])
        folders = browse(g, FolderRequest(drive="C", folder=root))
        videos = next(x for x in folders.children if x.name == "Videos")
        assert videos.size == 2 * len(content)
        reply = g.chat.ask(Ask(drive="C", folder=videos.ref, text="Show largest files"))
        assert not reply.savable and reply.inference.rounds == 0
        assert {path for path, _ in reply.evidence[0].rows} == {str(source), str(twin)}
        # Simulate two interrupted attempts, strictly inside the disposable transfer roots.
        for action, original in [("finish_copy", source), ("discard_partial", twin)]:
            key = g.approvals.propose(store.settings().drives[0], Item.read(original), "D", True)
            final = destination.with_name(original.name)
            part = final.with_name(".guardian-" + uid() + ".partial")
            with part.open("xb") as f:
                f.write(content[:30000])
            Journal(store, key).record("copying", partial=str(part), identity=Item.read(part).identity)
            with store.tx() as db:
                db.execute("UPDATE proposals SET status='interrupted' WHERE id=?", (key,))
            with g.gate():
                review = g.partials.preview(ReviewPartial(id=key, allow_local_read=True))
                result = g.partials.decide(
                    PartialDecision(id=key, review=review.review, action=action, confirmed=True)
                )
            assert result.status == "verified" and not part.exists() and original.read_bytes() == content
            if action == "finish_copy":
                assert final.read_bytes() == content and result.verified_removed == 0
            else:
                assert not final.exists() and result.verified_removed == 30000
        count = len({os.lstat(p).st_dev for p in roots})
        print(
            f"Passed offline assistant, saved search, plan, approval, move, content verification, return, duplicate comparison, folder refresh, folder navigation, scoped chat and partial recovery using {count} NTFS volume(s)"
        )


if __name__ == "__main__":
    run()
