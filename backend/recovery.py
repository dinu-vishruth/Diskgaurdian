"""Read-only inspection of exact transfer locations. No replay or automatic deletion."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import windows
from .config import Strict
from .executor import digest, same_source
from .partials import eligible
from .policy import assert_personal, classify
from .scanner import Item, check_path
from .transfers import Operation


class InspectRequest(Operation):
    verify: bool = Field(default=False, strict=True)


class Observation(Strict):
    path: str
    state: Literal[
        "offline", "volume_changed", "missing", "inaccessible", "present", "changed", "matched"
    ]
    size: int | None = None


class Inspection(Operation):
    phase: str
    source: Observation
    destination: Observation
    partial: Observation | None
    verification: Literal["unavailable", "available", "verified", "mismatch", "blocked"]
    guidance: str
    can_review_partial: bool = False


def observe(disks, letter, volume, path, *, original=None, identity=None, expected=None):
    p = Path(path)
    result = Observation(path=str(p), state="offline")
    disk = disks.get(letter)
    if disk is None:
        return result, None
    if disk.volume != volume:
        result.state = "volume_changed"
        return result, None
    try:
        item = Item.read(p, check_path(disk.root, p))
    except FileNotFoundError:
        result.state = "missing"
        return result, None
    except (ValueError, OSError):
        result.state = "inaccessible"
        return result, None
    result.size = item.size
    result.state = "present"
    if original is not None:
        result.state = "matched" if original == item else "changed"
    elif identity is not None:
        result.state = (
            "matched"
            if item.identity == identity and (expected is None or item.size == expected)
            else "changed"
        )
    return result, item


def inspect_transfer(approvals, request: InspectRequest) -> Inspection:
    key = request.id
    row, data, item = approvals.read(key)
    store = approvals.store
    settings = store.settings()
    if not settings or row["status"] not in {
        "interrupted",
        "failed",
        "expired",
        "cancelled",
        "verified",
    }:
        raise ValueError("Only completed or interrupted transfer attempts can be inspected")
    matches = store.rows("SELECT * FROM transfer_journal WHERE operation=?", key)
    checkpoint = matches[0] if matches else {}
    if not matches and row["status"] == "expired":
        raise ValueError("No transfer was started for this review")
    drives = approvals.discover()
    source, _ = observe(drives, data["drive"], row["volume"], item.path, original=item)
    dst = Path(data["destination"])
    target = data["target"]
    volume = data["target_volume"]
    identity = checkpoint.get("identity") or data.get("receipt", {}).get("identity")
    destination, copy = observe(drives, target, volume, dst, identity=identity, expected=item.size)
    partial = None
    if checkpoint.get("partial"):
        tmp = Path(checkpoint["partial"])
        if tmp.parent == dst.parent and re.fullmatch(r"\.guardian-[a-f0-9]{32}\.partial", tmp.name):
            partial, _ = observe(drives, target, volume, tmp, identity=identity)
    verification = "unavailable"
    if checkpoint.get("digest") and copy and destination.state == "matched":
        disk = drives[target]
        if classify(copy, settings, disk.root)[0] != "B":
            verification = "blocked"
        elif not request.verify:
            verification = "available"
        else:
            try:
                assert_personal(dst, disk.root)
                with windows.pin(disk.root, dst.parent), windows.exclusive(dst) as file:
                    same_source(file, copy)
                    value = digest(file)
                    same_source(file, copy)
                    verification = "verified" if value == checkpoint["digest"] else "mismatch"
            except (ValueError, OSError):
                verification = "blocked"
    can_review = bool(
        eligible(row, data, checkpoint)
        and source.state == "matched"
        and destination.state == "missing"
        and partial
        and partial.state == "matched"
        and partial.size
        and partial.size <= item.size
    )
    if can_review:
        guidance = "The temporary file has the recorded ID. A separate local comparison can check whether it is safe to finish as a copy or discard."
    elif verification == "mismatch":
        guidance = "Destination content differs from the verified transfer. Preserve both locations and check your backup."
    elif source.state in {"offline", "volume_changed"} or destination.state in {
        "offline",
        "volume_changed",
    }:
        guidance = "Reconnect the original volumes before making any recovery decision."
    elif verification == "verified" and source.state == "missing":
        guidance = "The destination matches the verified bytes. The original path is absent. Keep the destination and back it up."
    elif verification == "verified" and source.state == "matched":
        guidance = "The original metadata still matches and the destination passed verification. Keep both until you have reviewed them."
    elif source.state == "matched" and destination.state == "missing":
        guidance = "The original metadata matches. Leave any partial file alone. A retry requires a fresh review."
    elif verification == "available":
        guidance = "The destination has the recorded file ID and length. Verify its contents before relying on it."
    else:
        guidance = "The outcome is uncertain. Preserve available copies and inspect both locations before retrying."
    store.event(
        "transfer_inspected",
        key,
        source=source.state,
        destination=destination.state,
        verification=verification,
        partial=partial.state if partial else None,
    )
    return Inspection(
        id=key,
        phase=checkpoint.get("phase", "no_checkpoint"),
        source=source,
        destination=destination,
        partial=partial,
        verification=verification,
        guidance=guidance,
        can_review_partial=can_review,
    )
