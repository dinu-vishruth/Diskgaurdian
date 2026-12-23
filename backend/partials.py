"""One-time recovery of a journaled temporary transfer. Never open the original for writing."""

from __future__ import annotations

import hashlib
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import windows
from .config import Settings
from .database import encode, uid
from .executor import current, destination_budget, digest, match, require_absent, same_source
from .monitoring import Disk
from .policy import assert_personal, classify, protected
from .scanner import Item, check_path
from .transfers import Cancelled, Operation

TTL = 600
BLOCK = 512 * 1024
Action = Literal["finish_copy", "discard_partial"]


class ReviewPartial(Operation):
    allow_local_read: bool = Field(strict=True)


class PartialDecision(Operation):
    review: str = Field(pattern="^[a-f0-9]{32}$")
    action: Action
    confirmed: bool = Field(strict=True)


class PartialPreview(Operation):
    review: str
    expires_at: float
    source: str
    partial: str
    destination: str
    source_id: str
    partial_id: str
    modified: str
    source_size: int
    partial_size: int
    remaining: int
    budget: int
    can_finish: bool


class PartialReceipt(Operation):
    at: float
    action: Action
    status: Literal["executing", "verified", "failed", "cancelled", "uncertain", "interrupted"]
    partial_size: int
    source_size: int
    before: int | None = None
    after: int | None = None
    free_delta: int | None = None
    verified_removed: int = 0
    issue: str | None = None


@dataclass(frozen=True)
class Transfer:
    data: dict
    settings: Settings
    source: Disk
    target: Disk
    original: Item
    destination: Path
    temporary: Path
    journal: dict


@dataclass(frozen=True)
class Evidence:
    operation: str
    version: str
    original: Item
    partial: Item
    destination: Path
    source_volume: str
    target_volume: str
    checkpoint: bytes | None


@dataclass(frozen=True)
class Snapshot:
    evidence: Evidence
    fingerprint: bytes
    expires: float
    can_finish: bool


def eligible(row, data, journal):
    return (
        row["status"] in {"failed", "interrupted", "cancelled"}
        and data.get("action") in {"move", "copy"}
        and data.get("classification") == "B"
        and not data.get("restore")
        and data.get("partial_recovery", {}).get("status") not in {"verified", "executing"}
        and journal.get("phase") in {"copying", "copy_verified", "partial_retained"}
        and bool(journal.get("identity"))
        and bool(journal.get("partial"))
    )


def compare_prefix(g, settings, src, temp, proof):
    """Compare every existing temporary byte and bind the entire original to this review."""
    activity = g.approvals.activity
    rate = settings.comparison_mib_s * 1024**2
    start = time.monotonic()
    deadline = start + settings.comparison_seconds
    total = proof.original.size
    existing = proof.partial.size
    hasher = hashlib.sha256()
    done = 0
    while done < total:
        if g.stop.is_set():
            raise Cancelled()
        n = min(BLOCK, rate // 8, total - done)
        block = src.read(n)
        prefix = max(0, min(n, existing - done))
        if len(block) != n or (prefix and temp.read(prefix) != block[:prefix]):
            raise ValueError("Partial bytes differ from the original. Preserve both files.")
        hasher.update(block)
        done += n
        activity.update("checking_partial", done)
        delay = start + (done + min(done, existing)) / rate - time.monotonic()
        g.stop.wait(max(0, min(delay, deadline - time.monotonic())))
        if time.monotonic() >= deadline:
            raise ValueError("Comparison timed out. Review the comparison limits in Settings.")
    if src.read(1) or temp.read(1):
        raise ValueError("File length changed")
    same_source(src, proof.original)
    same_source(temp, proof.partial)
    fingerprint = hasher.digest()
    if proof.checkpoint is not None and fingerprint != proof.checkpoint:
        raise ValueError("The original no longer matches the saved checkpoint.")
    return fingerprint


class PartialRecovery:
    """Called under Guardian's job gate. A preview grants no write permission."""

    def __init__(self, guardian):
        self.g = guardian
        self.store = guardian.store
        self.activity = guardian.approvals.activity
        self.reviews: dict[str, Snapshot] = {}

    def clear(self):
        self.reviews.clear()

    def context(self, key) -> Transfer:
        row, data, original = self.g.approvals.read(key)
        records = self.store.rows("SELECT * FROM transfer_journal WHERE operation=?", key)
        if not records or not eligible(row, data, records[0]):
            raise ValueError("No recoverable temporary copy for this operation")
        settings, watch, source = self.g.watch(data["drive"])
        disks = self.g.discover()
        if watch.volume != row["volume"] or source.volume == data["target_volume"]:
            raise ValueError("Original volumes required")
        source = current(watch, original, settings, disks)
        target = match(disks, data["target"], data["target_volume"])
        journal = records[0]
        dest = Path(data["destination"])
        temp = Path(journal["partial"])
        if (
            dest != target.root / "DiskGuardian Transfers" / Path(original.path).name
            or temp.parent != dest.parent
            or not re.fullmatch(r"\.guardian-[a-f0-9]{32}\.partial", temp.name)
            or protected(temp, settings)
            or protected(dest, settings)
        ):
            raise ValueError("Unsupported or protected transfer location")
        return Transfer(data, settings, source, target, original, dest, temp, journal)

    def capacity(self, proof, settings, source, target, remaining=None):
        disks = self.g.discover()
        match(disks, source.drive, proof.source_volume)
        live = match(disks, target.drive, proof.target_volume)
        if self.store.get("settings_version") != proof.version:
            raise ValueError("Settings changed. Inspect again.")
        pending = self.store.pending()
        trigger, reserved, budget = destination_budget(live, settings, pending)
        conflict = any(
            p["target_volume"] == live.volume and Path(p["destination"]) == proof.destination
            for p in pending
        )
        if remaining is None:
            remaining = proof.original.size - proof.partial.size
        can_finish = not conflict and live.free > trigger + reserved and budget >= remaining
        return live, budget, can_finish

    @contextmanager
    def checked(self, key, context, snapshot=None, action=None):
        settings, source, target = context.settings, context.source, context.target
        original, dest, temp = context.original, context.destination, context.temporary
        journal = context.journal
        src_path = Path(original.path)
        with windows.pin(source.root, src_path.parent), windows.pin(target.root, dest.parent):
            require_absent(dest)
            assert_personal(src_path, source.root)
            assert_personal(dest, target.root)
            part = Item.read(temp, check_path(target.root, temp))
            if (
                part.identity != journal["identity"]
                or part.identity == original.identity
                or not 0 < part.size <= original.size
                or part.attrs & ~0x20A0
                or classify(replace(part, path=str(dest)), settings, target.root)[0] != "B"
                or Item.read(src_path, check_path(source.root, src_path)) != original
            ):
                raise ValueError("Temporary transfer metadata does not qualify for recovery.")
            proof = Evidence(
                key,
                self.store.get("settings_version"),
                original,
                part,
                dest,
                source.volume,
                target.volume,
                journal["digest"],
            )
            if snapshot and snapshot.evidence != proof:
                raise ValueError("The reviewed files or settings changed. Inspect again.")
            with windows.exclusive(src_path) as src:
                same_source(src, original)
                # Close the temporary handle before verifying the old name, keeping the original locked.
                with windows.exclusive(
                    temp, remove=action == "discard_partial", resume=action == "finish_copy"
                ) as out:
                    same_source(out, part)
                    fingerprint = compare_prefix(self.g, settings, src, out, proof)
                    if snapshot and fingerprint != snapshot.fingerprint:
                        raise ValueError("The reviewed bytes changed. Preserve both files.")
                    assert_personal(src_path, source.root)
                    assert_personal(dest, target.root)
                    live, budget, can_finish = self.capacity(proof, settings, source, target)
                    self.activity.update("checking_partial", original.size)
                    if self.g.stop.is_set():
                        raise Cancelled()
                    if snapshot and time.monotonic() >= snapshot.expires:
                        raise ValueError("Review expired. Inspect again.")
                    require_absent(dest)
                    yield proof, fingerprint, live, budget, can_finish, src, out
                if action:
                    require_absent(temp)
                    same_source(src, original)
                    if action == "finish_copy":
                        final = Item.read(dest, check_path(target.root, dest))
                        if (
                            final.identity != part.identity
                            or final.size != original.size
                            or final.links != 1
                        ):
                            raise ValueError("Final receipt could not be verified.")
                    else:
                        require_absent(dest)

    def preview(self, request: ReviewPartial):
        if not request.allow_local_read:
            raise ValueError("Local comparison requires explicit permission.")
        key = request.id
        context = self.context(key)
        review = uid()
        self.store.event("partial_review_started", key, review=review)
        self.activity.start(key, context.original.size, "checking_partial")
        try:
            with self.checked(key, context) as (proof, fingerprint, _, budget, can_finish, _, _):
                original, part = proof.original, proof.partial
                result = PartialPreview(
                    id=key,
                    review=review,
                    expires_at=time.time() + TTL,
                    source=original.path,
                    partial=part.path,
                    destination=str(proof.destination),
                    source_id=original.identity,
                    partial_id=part.identity,
                    modified=str(part.mtime_ns),
                    source_size=original.size,
                    partial_size=part.size,
                    remaining=original.size - part.size,
                    budget=budget,
                    can_finish=can_finish,
                )
            self.reviews = {
                k: v
                for k, v in self.reviews.items()
                if v.evidence.operation != key and v.expires > time.monotonic()
            }
            if len(self.reviews) >= 4:
                self.reviews.pop(next(iter(self.reviews)))
            self.store.event(
                "partial_reviewed", key, review=review, compared=part.size, can_finish=can_finish
            )
            self.reviews[review] = Snapshot(proof, fingerprint, time.monotonic() + TTL, can_finish)
            return result
        except Cancelled as exc:
            self.store.event("partial_review_cancelled", key)
            raise ValueError("Comparison cancelled. No recovery authorized.") from exc
        except (ValueError, OSError) as exc:
            self.store.event("partial_review_blocked", key, error=type(exc).__name__)
            raise
        finally:
            self.activity.finish()

    def save(self, key, data, receipt, review):
        data["partial_recovery"] = receipt.model_dump()
        with self.store.tx() as db:
            db.execute("UPDATE proposals SET data=? WHERE id=?", (encode(data), key))
            self.store.event(
                "partial_recovery", key, review=review, **receipt.model_dump(exclude={"issue"})
            )

    def finish(self, context, proof, fingerprint, src, out):
        settings, source, target = context.settings, context.source, context.target
        original, dest = context.original, context.destination
        existing = proof.partial.size
        # No truncation. The old prefix has already been compared under the same exclusive handles.
        src.seek(existing)
        out.seek(existing)
        self.activity.update("copying", existing)
        while out.tell() < original.size:
            if self.g.stop.is_set():
                raise Cancelled()
            n = min(BLOCK, original.size - out.tell())
            block = src.read(n)
            if len(block) != n or out.write(block) != n:
                raise OSError("Incomplete append")
            self.activity.update("copying", out.tell())
        out.flush()
        os.fsync(out.fileno())
        if digest(out, self.activity, "checking_copy") != fingerprint:
            raise ValueError("The completed copy did not match the original.")
        windows.preserve(src, out)
        os.fsync(out.fileno())
        same_source(src, original)
        st = os.fstat(out.fileno())
        if (f"{st.st_dev}:{st.st_ino}", st.st_size, st.st_nlink) != (
            proof.partial.identity,
            original.size,
            1,
        ):
            raise ValueError("Temporary copy changed.")
        windows.verify_handle(windows.raw(out), Path(proof.partial.path))
        # Preserve evidence even if Windows stops between the rename and final receipt.
        with self.store.tx() as db:
            db.execute(
                "UPDATE transfer_journal SET digest=? WHERE operation=?", (fingerprint, proof.operation)
            )
            self.store.event("partial_copy_verified", proof.operation)
        if not self.capacity(proof, settings, source, target, remaining=0)[2]:
            raise ValueError("Destination headroom or reservation changed.")
        require_absent(dest)
        if self.g.stop.is_set():
            raise Cancelled()
        self.activity.update("finalizing", original.size)
        windows.commit(out, dest)
        os.fsync(out.fileno())
        windows.verify_handle(windows.raw(out), dest)

    def decide(self, request: PartialDecision):
        snapshot = self.reviews.pop(request.review, None)
        key = request.id
        action = request.action
        if (
            not request.confirmed
            or action not in ("finish_copy", "discard_partial")
            or not snapshot
            or snapshot.evidence.operation != key
            or time.monotonic() >= snapshot.expires
            or snapshot.evidence.version != self.store.get("settings_version")
            or (action == "finish_copy" and not snapshot.can_finish)
        ):
            raise ValueError("Unavailable, expired or unconfirmed partial review.")
        context = self.context(key)
        data, original = context.data, context.original
        source, target = context.source, context.target
        receipt = PartialReceipt(
            id=uid(),
            at=time.time(),
            action=action,
            status="executing",
            source_size=original.size,
            partial_size=snapshot.evidence.partial.size,
        )
        self.save(key, data, receipt, request.review)
        self.activity.start(key, original.size, "checking_partial")
        attempted = False
        try:
            with self.checked(key, context, snapshot, action) as (
                proof,
                fingerprint,
                live,
                _,
                can_finish,
                src,
                out,
            ):
                receipt.before = live.free
                if action == "finish_copy":
                    if not can_finish:
                        raise ValueError("Destination headroom or reservation changed.")
                    attempted = True
                    self.finish(context, proof, fingerprint, src, out)
                else:
                    self.activity.update("finalizing", original.size)
                    same_source(src, original)
                    same_source(out, proof.partial)
                    attempted = True
                    windows.dispose(out)
            attached = self.g.discover()
            match(attached, source.drive, source.volume)
            receipt.after = match(attached, target.drive, target.volume).free
            receipt.free_delta = receipt.after - receipt.before
            receipt.verified_removed = proof.partial.size if action == "discard_partial" else 0
            receipt.status = "verified"
        except Cancelled:
            receipt.status = "cancelled"
            receipt.issue = (
                "Stopped before finalization. The temporary copy may be longer. Inspect again."
            )
        except (OSError, ValueError):
            receipt.status = "uncertain" if attempted else "failed"
            receipt.issue = (
                "Could not verify the final outcome. Preserve available files and inspect again."
                if attempted
                else "Recovery blocked. Check both drives and review the files again."
            )
        finally:
            self.activity.finish()
        self.save(key, data, receipt, request.review)
        if attempted:
            self.g.planner.clear()
            self.g.chat.clear()
        return receipt
