"""Policy-controlled pip maintenance. Never dispatch a shell command or a caller-supplied path."""

from __future__ import annotations

import os
import time
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from . import pip_cache, windows
from .config import Key, Strict
from .database import decode, encode, uid
from .executor import same_source
from .monitoring import S
from .pip_cache import Budget, Limited, Proof, root_identity, verified
from .planner import Identity

ID = Annotated[str, Field(pattern="^[a-f0-9]{32}$")]
HOURS = Annotated[int, Field(ge=1, le=87600, strict=True)]
TTL = 600


class InspectCache(Strict):
    drive: Key
    volume: str = Field(min_length=1, max_length=100)
    allow_local_read: bool = Field(strict=True)


class Wheel(Strict):
    identity: Identity
    package: str
    version: str
    path: str
    size: int
    modified: str

    @classmethod
    def of(cls, proof):
        return cls(
            identity=proof.item.identity,
            package=proof.package,
            version=proof.version,
            path=proof.item.path,
            size=proof.item.size,
            modified=str(proof.item.mtime_ns),
        )


class Preview(Strict):
    id: ID
    drive: Key
    volume: str
    expires_at: float
    entries: int
    excluded: dict[str, int]
    limited: bool
    wheels: list[Wheel]


class CacheDecision(Strict):
    preview: ID
    identity: Identity
    action: Literal["remove_once", "authorize_identical"]
    confirmed: bool = Field(strict=True)
    minimum_hours: HOURS | None = None

    @model_validator(mode="after")
    def valid(self):
        if (self.action == "authorize_identical") != (self.minimum_hours is not None):
            raise ValueError("Only recurring permission requires a minimum age")
        return self


class Rule(Strict):
    id: ID
    drive: Key
    volume: str
    path: str
    size: int
    at: float
    minimum_hours: HOURS
    active: bool


class Receipt(Strict):
    id: ID
    at: float
    drive: Key
    volume: str
    path: str
    mode: Literal["once", "automatic"]
    rule: str | None = None
    investigation: str | None = None
    status: Literal["executing", "verified", "failed", "uncertain", "interrupted", "cancelled"]
    size: int
    modified: str
    before: int
    target: int
    after: int | None = None
    observed_delta: int | None = None
    shortfall: int | None = None
    verified_logical: int = 0
    issue: str | None = None


class CleanupState(Strict):
    rules: list[Rule]
    receipts: list[Receipt]


@dataclass(frozen=True)
class Snapshot:
    drive: str
    volume: str
    version: str
    deadline: float
    proofs: dict[str, Proof]


def signature(x: Proof):
    return dict(
        path=x.item.path, size=x.item.size, root_id=x.root_id, digest=x.digest, origin=x.origin_digest
    )


def absent(path):
    # lexists() can also return false on access errors. Require an actual missing file.
    try:
        os.lstat(path)
    except FileNotFoundError:
        return True
    return False


class Maintenance:
    """All write paths are called under the single Guardian job gate."""

    def __init__(self, g, root):
        self.g = g
        self.root = root
        self.store = g.store
        self.previews: dict[str, Snapshot] = {}

    def clear(self):
        self.previews.clear()

    def state(self):
        with self.store.lock:
            rules = [
                Rule(**r)
                for r in self.store.rows(
                    "SELECT id,drive,volume,path,size,at,minimum_hours,active FROM cache_rules ORDER BY at DESC"
                )
            ]
            receipts = [
                Receipt.model_validate_json(r["data"]).model_copy(update={"status": r["status"]})
                for r in self.store.rows(
                    "SELECT status,data FROM cache_receipts ORDER BY at DESC LIMIT 100"
                )
            ]
        return CleanupState(rules=rules, receipts=receipts)

    @contextmanager
    def job(self, drive, reason):
        self.g.cancel.clear()
        self.g.job = dict(id=uid(), reason=reason, drive=drive)
        try:
            yield
        finally:
            self.g.job = None

    def preview(self, request):
        if not request.allow_local_read:
            raise ValueError("Local inspection requires explicit consent")
        s, w, d = self.g.watch(request.drive)
        if w.volume != request.volume:
            raise ValueError("Selected volume changed")
        if not self.root or not self.root.is_relative_to(d.root):
            raise ValueError("No default pip cache on this volume or profile")
        try:
            root_identity(d, self.root, s)
        except FileNotFoundError as exc:
            raise ValueError("No default pip wheel cache found on this drive") from exc
        trace = uid()
        excluded = Counter()
        found = {}
        limited = False
        budget = Budget(self.g, s)
        with self.job(w.drive, "cache_preview"):
            self.store.event("cache_inspection", trace, drive=w.drive)
            try:
                with closing(pip_cache.candidates(d, self.root, s, budget, excluded)) as paths:
                    for p in paths:
                        try:
                            with verified(d, self.root, p, s, budget) as (proof, _):
                                found[proof.item.identity] = proof
                        except (ValueError, OSError):
                            excluded["unverified or busy"] += 1
                        if len(found) >= 24:
                            limited = True
                            break
            except Limited:
                limited = True
            if self.g.cancel.is_set() or self.g.stop.is_set():
                self.store.event("cache_inspection_cancelled", trace)
                raise ValueError("Inspection cancelled. No permission granted.")
        self.g.watch(w.drive)
        self.previews = {k: v for k, v in self.previews.items() if v.deadline > time.monotonic()}
        if len(self.previews) >= 4:
            self.previews.pop(next(iter(self.previews)))
        if found:
            self.previews[trace] = Snapshot(
                w.drive, w.volume, self.store.get("settings_version"), time.monotonic() + TTL, found
            )
        self.store.event(
            "cache_preview", trace, eligible=len(found), limited=limited, excluded=dict(excluded)
        )
        return Preview(
            id=trace,
            drive=w.drive,
            volume=w.volume,
            expires_at=time.time() + TTL,
            entries=budget.entries,
            excluded=dict(excluded),
            limited=limited,
            wheels=sorted((Wheel.of(x) for x in found.values()), key=lambda x: -x.size),
        )

    def revoke(self, key):
        with self.store.tx() as db:
            if not db.execute("DELETE FROM cache_rules WHERE id=?", (key,)).rowcount:
                raise ValueError("Rule no longer exists")
            self.store.event("cache_rule_revoked", key)
        self.clear()
        return {"revoked": True}

    def decide(self, request):
        snap = self.previews.pop(request.preview, None)
        if (
            not request.confirmed
            or not snap
            or snap.deadline <= time.monotonic()
            or snap.version != self.store.get("settings_version")
        ):
            raise ValueError("Confirmation missing or preview expired. Inspect again.")
        proof = snap.proofs.get(request.identity)
        if not proof:
            raise ValueError("Choose one file from this preview")
        s, w, d = self.g.watch(snap.drive)
        if w.volume != snap.volume:
            raise ValueError("Volume changed")
        with self.job(w.drive, "cache_check"):
            self.store.event("cache_decision", request.preview, action=request.action, drive=w.drive)
            if request.action == "authorize_identical":
                try:
                    with verified(
                        d, self.root, Path(proof.item.path), s, Budget(self.g, s), expected=proof
                    ) as (
                        current,
                        _,
                    ):
                        if current != proof:
                            raise ValueError("Cache file changed. Inspect again.")
                        self.g.watch(w.drive)
                        if (
                            time.monotonic() >= snap.deadline
                            or self.g.cancel.is_set()
                            or self.g.stop.is_set()
                        ):
                            raise ValueError("Authorization cancelled or expired")
                        return self.grant(w, proof, request.minimum_hours, request.preview)
                except Limited as exc:
                    raise ValueError("Verification cancelled or timed out") from exc
            return self.execute(s, w, d, proof=proof, deadline=snap.deadline, preview=request.preview)

    def grant(self, w, proof, hours, preview):
        rule = Rule(
            id=uid(),
            at=time.time(),
            drive=w.drive,
            volume=w.volume,
            path=proof.item.path,
            size=proof.item.size,
            minimum_hours=hours,
            active=True,
        )
        with self.store.tx() as db:
            if db.execute("SELECT count(*) FROM cache_rules").fetchone()[0] >= 50:
                raise ValueError("Revoke an existing rule first")
            if db.execute(
                "SELECT 1 FROM cache_rules WHERE volume=? AND path=?", (w.volume, rule.path)
            ).fetchone():
                raise ValueError("Revoke the existing rule for this file first")
            db.execute(
                "INSERT INTO cache_rules VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    rule.id,
                    rule.at,
                    rule.drive,
                    rule.volume,
                    rule.path,
                    rule.size,
                    hours,
                    1,
                    encode(signature(proof)),
                ),
            )
            self.store.event(
                "cache_rule_granted",
                rule.id,
                preview=preview,
                drive=w.drive,
                minimum_hours=hours,
                size=rule.size,
            )
        return rule

    def automatic(self, s, w, d, m, trace):
        if not (
            s.monitoring
            and m.low
            and m.state == S.INVESTIGATING
            and self.root
            and self.root.is_relative_to(d.root)
            and d.free <= w.limits(d.total)[0]
        ):
            return None
        if (
            self.g.cancel.is_set()
            or self.g.stop.is_set()
            or time.time() - self.store.get("cache_attempt:" + w.volume, 0) < s.cooldown * 60
        ):
            return None
        rules = self.store.rows(
            "SELECT * FROM cache_rules WHERE active=1 AND volume=? AND drive=? ORDER BY at",
            w.volume,
            w.drive,
        )
        for rule in rules:
            p = Path(rule["path"])
            try:
                root_identity(d, self.root, s)
                p.relative_to(self.root)
                with windows.pin(d.root, p.parent):
                    if absent(p):
                        continue
                    stamp = os.lstat(p)
                    if (
                        max(stamp.st_mtime_ns, getattr(stamp, "st_birthtime_ns", 0))
                        > time.time_ns() - rule["minimum_hours"] * 3600 * 10**9
                    ):
                        continue
            except FileNotFoundError:
                continue
            except (ValueError, OSError):
                # The guarded execution path records and suspends invalid rules.
                pass
            if self.g.cancel.is_set() or self.g.stop.is_set():
                return None
            return self.execute(s, w, d, rule=rule, investigation=trace, monitor=m)
        return None

    def journal(self, receipt):
        with self.store.tx() as db:
            db.execute(
                "INSERT OR REPLACE INTO cache_receipts VALUES(?,?,?,?,?)",
                (receipt.id, receipt.at, receipt.volume, receipt.status, receipt.model_dump_json()),
            )

    def execute(
        self,
        s,
        w,
        d,
        *,
        proof=None,
        rule=None,
        deadline=None,
        preview=None,
        investigation=None,
        monitor=None,
    ):
        automatic = rule is not None
        path = Path(rule["path"] if automatic else proof.item.path)
        m = monitor or self.store.monitor(w.volume)
        if not automatic:
            m.sample(w, d)
            m.change(S.INVESTIGATING)
        m.change(S.EXECUTING)
        receipt = Receipt(
            id=uid(),
            at=time.time(),
            drive=w.drive,
            volume=w.volume,
            path=str(path),
            mode="automatic" if automatic else "once",
            rule=rule["id"] if automatic else None,
            investigation=investigation,
            status="executing",
            size=rule["size"] if automatic else proof.item.size,
            modified="" if automatic else str(proof.item.mtime_ns),
            before=d.free,
            target=w.limits(d.total)[1],
        )
        with self.store.tx() as db:
            if automatic:
                # Claim before I/O. A crash or failure leaves the standing grant suspended.
                if not db.execute(
                    "UPDATE cache_rules SET active=0 WHERE id=? AND active=1", (rule["id"],)
                ).rowcount:
                    raise ValueError("Rule revoked")
            self.store.set("cache_attempt:" + w.volume, time.time())
            self.store.persist(w.volume, m)
            self.journal(receipt)
            self.store.event(
                "cache_started",
                receipt.id,
                preview=preview,
                rule=receipt.rule,
                investigation=investigation,
                classification="A" if automatic else "B",
                drive=w.drive,
                mode=receipt.mode,
            )
        requested = False
        budget = Budget(self.g, s)
        try:
            root_identity(d, self.root, s)
            path.relative_to(self.root)
            with windows.pin(d.root, path.parent):
                with verified(
                    d,
                    self.root,
                    path,
                    s,
                    budget,
                    remove=True,
                    expected=proof,
                    rule=decode(rule["data"]) if automatic else None,
                ) as (current, handle):
                    item = current.item
                    receipt.modified = str(item.mtime_ns)
                    if automatic:
                        if (
                            signature(current) != decode(rule["data"])
                            or item.size != rule["size"]
                            or max(item.created_ns, item.mtime_ns)
                            > time.time_ns() - rule["minimum_hours"] * 3600 * 10**9
                        ):
                            raise ValueError("Rule mismatch")
                    elif current != proof:
                        raise ValueError("Stale review")
                    active, _, before = self.g.watch(w.drive)
                    if active != s or before.volume != d.volume or before.fs.upper() != "NTFS":
                        raise ValueError("Volume or policy changed")
                    receipt.before = before.free
                    trigger, receipt.target = w.limits(before.total)
                    if automatic and before.free > trigger:
                        raise ValueError("Storage pressure resolved")
                    self.journal(receipt)
                    budget.check()
                    if deadline and time.monotonic() >= deadline:
                        raise ValueError("Preview expired")
                    same_source(handle, item)
                    requested = True
                    windows.dispose(handle)
                m.change(S.VERIFYING)
                self.store.persist(w.volume, m)
                after = self.g.watch(w.drive)[2]
                if (
                    after.volume != w.volume
                    or not absent(path)
                    or root_identity(after, self.root, s) != current.root_id
                ):
                    raise ValueError("Outcome uncertain")
                receipt.after = after.free
                receipt.observed_delta = after.free - before.free
                receipt.shortfall = max(0, receipt.target - after.free)
                receipt.verified_logical = item.size
                receipt.status = "verified"
        except Limited:
            receipt.status = "cancelled"
            receipt.issue = "Verification cancelled or timed out"
        except (OSError, ValueError):
            receipt.status = "uncertain" if requested else "failed"
            receipt.issue = (
                "Could not verify removal. Inspect the cache before retrying."
                if requested
                else "File, permission or volume changed, storage recovered, or the file is unavailable."
            )
        if m.state == S.EXECUTING:
            m.change(S.VERIFYING)
        with self.store.tx() as db:
            if receipt.status == "verified":
                db.execute("DELETE FROM file_index WHERE volume=? AND id=?", (w.volume, item.identity))
                if automatic:
                    db.execute("UPDATE cache_rules SET active=1 WHERE id=?", (rule["id"],))
            self.journal(receipt)
            self.store.event(
                "cache_result",
                receipt.id,
                mode=receipt.mode,
                rule=receipt.rule,
                status=receipt.status,
                logical=receipt.verified_logical,
                observed_delta=receipt.observed_delta,
                shortfall=receipt.shortfall,
            )
        self.clear()
        if requested:
            self.g.planner.clear()
            self.g.chat.clear()
        if not automatic:
            self.store.persist(w.volume, m)
            self.g.observe(s, self.g.discover())
        return receipt
