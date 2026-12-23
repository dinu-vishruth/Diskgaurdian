import os
import time
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path

import psutil

from .config import Watch


@dataclass(frozen=True)
class Disk:
    drive: str
    root: Path
    volume: str
    total: int
    free: int
    fs: str = "NTFS"


def discover() -> dict[str, Disk]:
    result = {}
    for d in psutil.disk_partitions():
        if "fixed" not in d.opts and "removable" not in d.opts:
            continue
        if len(d.mountpoint) != 3 or d.mountpoint[1:] != ":\\":
            continue
        root = Path(d.mountpoint)
        try:
            usage = psutil.disk_usage(str(root))
            identity = str(os.lstat(root).st_dev)
            key = d.mountpoint[0].upper()
            if usage.total and identity != "0":
                result[key] = Disk(key, root, identity, usage.total, usage.free, d.fstype)
        except OSError:
            continue
    return result


class State(StrEnum):
    def _generate_next_value_(name, start, count, last_values):
        return name

    UNCONFIGURED = auto()
    HEALTHY = auto()
    LOW_STORAGE = auto()
    INVESTIGATING = auto()
    AWAITING_APPROVAL = auto()
    EXECUTING = auto()
    VERIFYING = auto()
    RECOVERED = auto()
    ERROR = auto()


S = State
EDGES = {
    S.UNCONFIGURED: {S.HEALTHY, S.LOW_STORAGE},
    S.HEALTHY: {S.LOW_STORAGE, S.INVESTIGATING, S.AWAITING_APPROVAL},
    S.LOW_STORAGE: {S.INVESTIGATING, S.RECOVERED, S.AWAITING_APPROVAL},
    S.INVESTIGATING: {S.LOW_STORAGE, S.HEALTHY, S.RECOVERED, S.AWAITING_APPROVAL, S.EXECUTING},
    S.AWAITING_APPROVAL: {S.EXECUTING, S.INVESTIGATING, S.HEALTHY, S.LOW_STORAGE, S.RECOVERED},
    S.EXECUTING: {S.VERIFYING},
    S.VERIFYING: {S.RECOVERED, S.LOW_STORAGE, S.HEALTHY, S.AWAITING_APPROVAL},
    S.RECOVERED: {S.HEALTHY, S.LOW_STORAGE, S.INVESTIGATING, S.AWAITING_APPROVAL},
    S.ERROR: {S.LOW_STORAGE, S.HEALTHY, S.INVESTIGATING, S.RECOVERED, S.AWAITING_APPROVAL},
}


@dataclass
class Monitor:
    state: State = S.UNCONFIGURED
    low: bool = False
    investigated: float = 0
    notified: float = 0
    forecast_notified: float = 0
    warned: bool = False
    maintenance: float = 0
    daily: str = ""

    def change(self, new: State):
        if self.state != new and new != S.ERROR and new not in EDGES[self.state]:
            raise ValueError("Invalid monitor transition")
        self.state = new

    def sample(self, w: Watch, d: Disk | None, pending=False):
        if d is None or d.volume != w.volume:
            self.change(S.ERROR)
            return
        low, high = w.limits(d.total)
        was = self.low
        self.low = d.free < high if was else d.free <= low
        if self.low:
            self.warned = False
        self.change(
            S.AWAITING_APPROVAL
            if pending
            else S.LOW_STORAGE
            if self.low
            else S.RECOVERED
            if was
            else S.HEALTHY
        )

    def due(self, cooldown: int, now: float | None = None):
        return (
            self.state != S.ERROR
            and self.low
            and (
                not self.investigated
                or (now if now is not None else time.time()) - self.investigated >= cooldown * 60
            )
        )
