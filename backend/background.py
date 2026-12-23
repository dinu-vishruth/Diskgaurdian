"""Temporary monitoring controls and a bounded inbox backed by the local audit log."""

import time
from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import Field

from .config import Key, Strict
from .database import decode, uid


class Pause(Strict):
    target: Literal["scans", "alerts"]
    minutes: int = Field(strict=True, ge=0, le=1440)


class Acknowledge(Strict):
    ids: list[Annotated[str, Field(pattern="^[a-f0-9]{32}$")]] = Field(min_length=1, max_length=50)


class Alert(Strict):
    id: str
    at: float
    drive: Key
    message: str
    free: int | None
    trigger: int | None
    delivery: Literal["history", "submitted", "failed", "unknown"]
    unread: bool


class BackgroundStatus(Strict):
    mode: Literal["preview", "manual", "monitoring"]
    last_check: float | None
    next_check: float | None
    scans_until: float | None
    alerts_until: float | None
    quiet: bool
    battery_hold: bool
    tray: Literal["off", "available", "unavailable"]
    alerts: list[Alert]


def quiet(s, now):
    a, b = s.quiet_start, s.quiet_end
    if not a:
        return False
    return a <= now < b if a < b else now >= a or now < b


def next_check(s, now):
    """Wall-clock daily deadline can precede even a 24-hour sampling interval."""
    if not s or not s.monitoring:
        return None
    due = now + s.interval * 60
    if s.daily:
        hour, minute = map(int, s.daily.split(":"))
        target = datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target.timestamp() <= now:
            target += timedelta(days=1)
        due = min(due, target.timestamp())
    return due


class Background:
    def __init__(self, guardian):
        self.g = guardian
        self.store = guardian.store
        self.due = None
        self.battery_hold = False
        self.tray = None

    def until(self, target):
        deadline = self.store.get("pause:" + target, 0)
        return deadline if deadline > time.time() else None

    def pause(self, request: Pause, origin="dashboard"):
        with self.g.gate(), self.store.tx():
            s = self.store.settings()
            if not s or not s.monitoring:
                raise ValueError("Enable background monitoring in Settings first")
            if request.target == "alerts" and not s.notifications:
                raise ValueError("Notifications are disabled in Settings")
            until = time.time() + request.minutes * 60 if request.minutes else 0
            self.store.set("pause:" + request.target, until)
            self.store.event(
                "background_pause" if until else "background_resume",
                target=request.target,
                until=until,
                origin=origin,
            )
        # Changing a timer never triggers an extra scan or maintenance attempt.

    def check(self, origin="dashboard"):
        with self.g.gate():
            settings = self.store.settings()
            if not settings:
                raise ValueError("Complete setup first")
            disks = self.g.discover()
            with self.store.tx():
                self.g.observe(settings, disks)
                self.store.event("capacity_check", origin=origin, drives=len(settings.drives))

    def alerts(self):
        seen = set(self.store.get("alerts_seen", []))
        rows = self.store.rows(
            """SELECT at,trace,data FROM events WHERE kind='notification'
               ORDER BY at DESC,rowid DESC LIMIT 50"""
        )
        result = []
        for row in rows:
            data = decode(row["data"])
            trace = row["trace"]
            result.append(
                Alert(
                    id=trace,
                    at=row["at"],
                    drive=data["drive"],
                    message=data["message"],
                    free=data.get("free"),
                    trigger=data.get("trigger"),
                    delivery=data.get("delivery", "unknown"),
                    unread=bool(trace and trace not in seen),
                )
            )
        return result

    def acknowledge(self, request: Acknowledge):
        with self.store.tx():
            if not self.store.settings():
                raise ValueError("Complete setup first")
            current = {a.id for a in self.alerts() if a.id}
            known = current.intersection(request.ids)
            if not known:
                raise ValueError("Alert list changed. Refresh and try again.")
            seen = current.intersection(self.store.get("alerts_seen", []))
            self.store.set("alerts_seen", sorted(seen | known))
            if known - seen:
                self.store.event("alerts_read", count=len(known - seen))

    def send(self, settings, watch, monitor, message, suffix, **evidence):
        # Commit the cooldown and evidence before crossing the OS boundary.
        key = uid()
        desktop = settings.tray and self.g.notify is not None
        with self.store.tx():
            self.store.persist(watch.volume, monitor)
            self.store.event(
                "notification",
                key,
                drive=watch.drive,
                message=message,
                delivery="unknown" if desktop else "history",
                **evidence,
            )
        if not desktop:
            return
        try:
            submitted = self.g.notify(f"{watch.drive}: {message.rstrip('.')}. {suffix}")
        except Exception:
            submitted = False
        # A successful shell request does not prove that Windows displayed a banner.
        with self.store.tx() as db:
            db.execute(
                """UPDATE events SET data=json_set(data,'$.delivery',?)
                          WHERE kind='notification' AND trace=?""",
                ("failed" if submitted is False else "submitted" if submitted else "unknown", key),
            )

    def status(self):
        with self.store.lock:
            s = self.store.settings()
            active = bool(s and s.monitoring)
            enabled = s.tray if s else True
            available = self.tray.visible if self.tray else bool(self.g.notify)
            return BackgroundStatus(
                mode="monitoring" if active else "manual" if s else "preview",
                last_check=self.store.get("last_capacity_check") if s else None,
                next_check=self.due if active else None,
                scans_until=self.until("scans") if active else None,
                alerts_until=self.until("alerts") if active and s.notifications else None,
                quiet=bool(active and s.notifications and quiet(s, datetime.now().strftime("%H:%M"))),
                battery_hold=bool(active and s.battery_saver and self.battery_hold),
                tray="off" if not enabled else "available" if available else "unavailable",
                alerts=self.alerts() if s else [],
            )
