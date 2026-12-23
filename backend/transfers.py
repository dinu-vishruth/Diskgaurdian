"""Transfer checkpoints and a cancellation boundary shared by the UI and executor."""

from __future__ import annotations

import threading
import time
from typing import Literal

from pydantic import Field

from .config import Strict


class Operation(Strict):
    id: str = Field(pattern="^[a-f0-9]{32}$")


class Progress(Operation):
    phase: Literal["copying", "checking_source", "checking_partial", "checking_copy", "finalizing"]
    completed: int
    total: int
    cancelling: bool = False


class Cancelled(Exception):
    pass


class TransferActivity:
    def __init__(self):
        self._lock = threading.Lock()
        self._state: Progress | None = None

    def snapshot(self):
        with self._lock:
            return self._state.model_copy() if self._state else None

    def start(self, key, size, phase="copying"):
        with self._lock:
            self._state = Progress(id=key, phase=phase, completed=0, total=size)

    def cancel(self, key):
        with self._lock:
            if not self._state or self._state.id != key or self._state.phase == "finalizing":
                raise ValueError("This transfer can no longer be cancelled")
            self._state.cancelling = True

    def update(self, phase, completed):
        with self._lock:
            if self._state is None:
                raise RuntimeError("No active transfer")
            if self._state.cancelling:
                raise Cancelled()
            self._state.phase = phase
            self._state.completed = completed

    def finish(self):
        with self._lock:
            self._state = None


class Journal:
    """Store local proof separately. Digests never appear in logs or API responses."""

    def __init__(self, store, key):
        self.store = store
        self.key = key

    def record(self, phase, *, partial=None, identity=None, digest=None):
        with self.store.tx() as db:
            db.execute(
                """INSERT INTO transfer_journal(operation,phase,at,partial,identity,digest)
                          VALUES(?,?,?,?,?,?) ON CONFLICT(operation) DO UPDATE SET
                          phase=excluded.phase, at=excluded.at,
                          partial=coalesce(excluded.partial,partial),
                          identity=coalesce(excluded.identity,identity),
                          digest=coalesce(excluded.digest,digest)""",
                (self.key, phase, time.time(), partial, identity, digest),
            )
            self.store.event(phase, self.key)
