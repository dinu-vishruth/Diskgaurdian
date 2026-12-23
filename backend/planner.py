"""Read-only previews and all-or-nothing creation of pending move proposals."""

from __future__ import annotations

import time
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from . import windows
from .config import Key, Strict
from .database import uid
from .executor import destination_budget, match, validate_destination
from .policy import assert_personal, classify
from .scanner import Item, check_path

PLAN_SECONDS = 600
MAX_CHOICES = 24
INDEX_LIMIT = 1000
Identity = Annotated[str, Field(pattern=r"^\d+:\d+$", max_length=100)]


class PreviewRequest(Strict):
    drive: Key
    target: Key
    target_volume: str = Field(min_length=1, max_length=100)


class QueueRequest(Strict):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    identities: list[Identity] = Field(min_length=1, max_length=MAX_CHOICES)


class Choice(Strict):
    identity: Identity
    path: str
    destination: str
    size: int
    modified: str
    category: str
    classification: Literal["B"] = "B"
    suggested: bool


class Plan(Strict):
    id: str
    drive: Key
    target: Key
    source_volume: str
    target_volume: str
    source_free: int
    target_free: int
    goal: int
    gap: int
    trigger: int
    reserved: int
    budget: int
    suggested_bytes: int
    shortfall: int
    choices: list[Choice]
    considered: int
    excluded: dict[str, int]
    limited: bool
    expires_at: float
    investigation: str | None


class QueueResult(Strict):
    ids: list[str]
    estimated_bytes: int


def selection(sizes: list[int], need: int, budget: int) -> tuple[int, ...]:
    """Minimize file count then overshoot. If unreachable, maximize the feasible recovery.

    Split up to 24 items into two sets of at most 4096 subsets each. Group the
    second half by count so each search needs only the first sufficient sum or
    the largest sum under the capacity bound.
    """
    if len(sizes) > MAX_CHOICES or any(n <= 0 for n in sizes):
        raise ValueError("Invalid candidate set")
    if need <= 0 or budget <= 0:
        return ()

    def subsets(start, end):
        rows = [(0, ())]
        for i in range(start, end):
            rows.extend(
                [(total + sizes[i], ids + (i,)) for total, ids in rows if total + sizes[i] <= budget]
            )
        return rows

    mid = len(sizes) // 2
    right = defaultdict(dict)
    for total, ids in subsets(mid, len(sizes)):
        group = right[len(ids)]
        group[total] = min(ids, group.get(total, ids))
    buckets = [(sorted(group), group) for group in right.values()]
    best = (1, 0, 0, ())
    for total, ids in subsets(0, mid):
        for sums, group in buckets:
            upper = bisect_right(sums, budget - total)
            if not upper:
                continue
            n = sums[min(upper - 1, bisect_left(sums, need - total))]
            recovered = total + n
            selected = ids + group[n]
            score = (
                (0, len(selected), recovered - need, selected)
                if recovered >= need
                else (1, -recovered, len(selected), selected)
            )
            if score < best:
                best = score
    return best[-1]


@dataclass(frozen=True)
class Snapshot:
    plan: Plan
    items: dict[str, Item]
    deadline: float
    settings_version: str


class Planner:
    """Only the service job gate may access these short-lived previews."""

    def __init__(self, guardian):
        self.g = guardian
        self.store = guardian.store
        self.snapshots: dict[str, Snapshot] = {}

    def clear(self):
        self.snapshots.clear()

    def preview(self, request: PreviewRequest) -> Plan:
        s, w, source = self.g.watch(request.drive)
        disks = self.g.discover()
        match(disks, w.drive, w.volume)
        target = match(disks, request.target, request.target_volume)
        if source.volume == target.volume:
            raise ValueError("Select a different destination volume")
        if w.destination == target.drive and w.destination_volume != target.volume:
            raise ValueError("Preferred destination changed. Review Settings first.")
        goal = w.limits(source.total)[1]
        gap = max(0, goal - source.free)
        pending = self.store.pending()
        trigger, reserved, budget = destination_budget(target, s, pending)
        excluded = Counter()
        latest = self.store.reports(source.volume, 1)
        report_id = latest[0]["id"] if latest else None
        choices = []
        folder = target.root / "DiskGuardian Transfers"
        suppressed = self.store.suppressed(w.volume)
        seen = set()
        checked = set()
        candidates = self.store.items(w.volume, limit=INDEX_LIMIT + 1) if gap and budget else []
        considered = 0
        deadline = time.monotonic() + s.tool_seconds
        for item in candidates[:INDEX_LIMIT]:
            if len(choices) >= MAX_CHOICES or time.monotonic() > deadline:
                break
            considered += 1
            p = Path(item.path)
            dest = folder / p.name
            if not item.size or item.size > budget:
                excluded["No gain or too large"] += 1
                continue
            if item.identity in suppressed:
                excluded["Prior decision or pending review"] += 1
                continue
            policy = classify(item, s, source.root)[0]
            if policy != "B":
                excluded["Protected" if policy == "C" else "Unknown"] += 1
                continue
            if dest in seen:
                excluded["Duplicate destination name"] += 1
                continue
            try:
                if Item.read(p, check_path(source.root, p)) != item:
                    excluded["Changed since scan"] += 1
                    continue
                assert_personal(p, source.root, checked)
                windows.check_metadata(p)
            except (OSError, ValueError):
                excluded["Unavailable or unsupported source"] += 1
                continue
            try:
                validate_destination(dest, folder, target, item, s, pending)
            except (OSError, ValueError):
                excluded["Conflicting or restricted destination"] += 1
                continue
            seen.add(dest)
            choices.append(item)

        suggested = selection([item.size for item in choices], gap, budget)
        size = sum(choices[i].size for i in suggested)
        plan = Plan(
            id=uid(),
            drive=w.drive,
            target=target.drive,
            source_volume=w.volume,
            target_volume=target.volume,
            source_free=source.free,
            target_free=target.free,
            goal=goal,
            gap=gap,
            trigger=trigger,
            reserved=reserved,
            budget=budget,
            suggested_bytes=size,
            shortfall=max(0, gap - size),
            choices=[
                Choice(
                    identity=x.identity,
                    path=x.path,
                    destination=str(folder / Path(x.path).name),
                    size=x.size,
                    modified=str(x.mtime_ns),
                    category=x.category,
                    suggested=i in suggested,
                )
                for i, x in enumerate(choices)
            ],
            considered=considered,
            excluded=dict(excluded),
            limited=considered < len(candidates),
            expires_at=time.time() + PLAN_SECONDS,
            investigation=report_id,
        )
        self.store.event(
            "plan_preview",
            plan.id,
            drive=w.drive,
            target=target.drive,
            gap=gap,
            choices=len(choices),
            suggested=size,
            shortfall=plan.shortfall,
            investigation=report_id,
            excluded=dict(excluded),
        )
        self.snapshots = {k: v for k, v in self.snapshots.items() if v.deadline > time.monotonic()}
        if len(self.snapshots) >= 8:
            self.snapshots.pop(next(iter(self.snapshots)))
        if choices:
            self.snapshots[plan.id] = Snapshot(
                plan,
                {x.identity: x for x in choices},
                time.monotonic() + PLAN_SECONDS,
                self.store.get("settings_version", ""),
            )
        return plan

    def queue(self, request: QueueRequest) -> QueueResult:
        snapshot = self.snapshots.pop(request.id, None)
        if not snapshot or snapshot.deadline <= time.monotonic():
            raise ValueError("Preview expired. Build a fresh plan.")
        try:
            return self._queue(snapshot, request.identities)
        except (OSError, ValueError):
            self.store.event("plan_invalidated", request.id)
            raise

    def _queue(self, snapshot, ids):
        plan = snapshot.plan
        if len(set(ids)) != len(ids) or not set(ids) <= snapshot.items.keys():
            raise ValueError("Choose distinct files from this preview")
        if snapshot.settings_version != self.store.get("settings_version", ""):
            raise ValueError("Settings changed. Rebuild this plan.")
        s, w, source = self.g.watch(plan.drive)
        if source.volume != plan.source_volume or source.free >= w.limits(source.total)[1]:
            raise ValueError("Source changed or the recovery target is already met")
        target = match(self.g.discover(), plan.target, plan.target_volume)
        latest = self.store.reports(source.volume, 1)
        if not latest or latest[0]["id"] != plan.investigation:
            raise ValueError("The index changed. Rebuild this plan.")
        if set(ids) & self.store.suppressed(source.volume):
            raise ValueError("A review decision changed. Rebuild this plan.")
        selected = [snapshot.items[i] for i in ids]
        size = sum(x.size for x in selected)
        if size > destination_budget(target, s, self.store.pending())[2]:
            raise ValueError("The selection exceeds available destination space")
        # Roll back the entire set on any invalid item. No transfer is authorized here.
        keys = []
        with self.store.tx():
            for item in selected:
                if self.store.item(w.volume, item.identity) != item:
                    raise ValueError("The indexed file changed. Scan again.")
                keys.append(
                    self.g.approvals.propose(
                        w,
                        item,
                        target.drive,
                        True,
                        trace=plan.investigation,
                        plan_id=plan.id,
                        expected_target=target.volume,
                    )
                )
            self.store.event("plan_queued", plan.id, operations=len(keys), estimated_bytes=size)
        return QueueResult(ids=keys, estimated_bytes=size)
