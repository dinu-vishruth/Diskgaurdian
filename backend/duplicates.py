"""One explicitly consented byte comparison. No stored fingerprints or write handles."""

from contextlib import ExitStack
from pathlib import Path
from time import monotonic
from typing import Literal

from pydantic import Field

from . import windows
from .config import Key, Strict
from .database import uid
from .executor import same_source
from .insights import require_report
from .planner import Identity
from .policy import assert_personal, classify
from .scanner import Item, check_path


class CompareRequest(Strict):
    drive: Key
    report: str = Field(pattern=r"^[a-f0-9]{32}$")
    identities: tuple[Identity, Identity]
    consent: bool = Field(strict=True)


class Comparison(Strict):
    id: str
    outcome: Literal["identical", "different", "cancelled", "timed_out"]
    compared: int
    size: int
    seconds: float


def compare_pair(g, request: CompareRequest):
    with g.gate():
        if not request.consent or len(set(request.identities)) != 2:
            raise ValueError("Select two distinct files and consent to a local read")
        s, w, d = g.watch(request.drive)
        require_report(g.store, w.volume, request.report)
        if d.fs.upper() != "NTFS":
            raise ValueError("Comparison requires local NTFS")
        items = [g.store.item(w.volume, k) for k in request.identities]
        a, b = items
        ext = Path(a.path).suffix.casefold()
        if not a.size or a.size != b.size or not ext or ext != Path(b.path).suffix.casefold():
            raise ValueError("Choose two files from the same candidate group")
        if any(classify(x, s, d.root)[0] != "B" for x in items):
            raise ValueError("Only supported personal files can be compared")
        trace = uid()
        g.cancel.clear()
        start = monotonic()
        g.job = dict(id=trace, reason="compare", drive=w.drive, total=a.size, completed=0)
        try:
            g.store.event(
                "comparison_started", trace, drive=w.drive, investigation=request.report, size=a.size
            )
            with ExitStack() as stack:
                files = []
                for x in items:
                    p = Path(x.path)
                    stack.enter_context(windows.pin(d.root, p.parent))
                    if Item.read(p, check_path(d.root, p)) != x:
                        raise ValueError("File changed. Refresh this folder before comparing.")
                    assert_personal(p, d.root)
                    windows.check_metadata(p)
                g.watch(w.drive)
                for x in items:
                    p = Path(x.path)
                    f = stack.enter_context(windows.exclusive(p))
                    same_source(f, x)
                    files.append(f)
                outcome = read_pair(g, files, a.size, s, start)
                for f, x in zip(files, items, strict=True):
                    same_source(f, x)
                g.watch(w.drive)
            result = Comparison(
                id=trace,
                outcome=outcome,
                compared=g.job["completed"],
                size=a.size,
                seconds=round(monotonic() - start, 3),
            )
            g.store.event(
                "comparison_finished",
                trace,
                outcome=outcome,
                compared=result.compared,
                seconds=result.seconds,
            )
            return result
        except Exception as exc:
            g.store.event("comparison_failed", trace, error=type(exc).__name__)
            raise
        finally:
            g.job = None


def read_pair(g, files, size, settings, start):
    """Hold both file identities stable. Limit combined I/O and stop on first difference."""
    left, right = files
    deadline = start + settings.comparison_seconds
    rate = settings.comparison_mib_s * 1024 * 1024
    checked = 0
    while checked < size:
        if g.cancel.is_set() or g.stop.is_set():
            return "cancelled"
        if monotonic() >= deadline:
            return "timed_out"
        n = min(size - checked, 512 * 1024, rate // 8)
        first = left.read(n)
        second = right.read(n)
        if len(first) != n or len(second) != n:
            raise ValueError("Incomplete read. No comparison available.")
        checked += n
        g.job = {**g.job, "completed": checked}
        delay = min(deadline, start + 2 * checked / rate) - monotonic()
        if g.cancel.wait(max(0, delay)) or g.stop.is_set():
            return "cancelled"
        if monotonic() >= deadline:
            return "timed_out"
        if first != second:
            return "different"
    return "identical"
