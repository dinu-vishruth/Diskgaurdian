"""One job gate for investigations, settings changes, decisions and background work."""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import psutil

from . import monitoring
from .agent import Investigation
from .analysis import compare, history, summarize
from .background import Background, next_check, quiet
from .config import Settings
from .database import uid
from .dialog import Conversation
from .executor import Approvals
from .maintenance import Maintenance
from .monitoring import S
from .partials import PartialRecovery
from .planner import Planner
from .scanner import check_path, scan


class Busy(Exception):
    pass


class ScanCancelled(Exception):
    pass


class IncompleteRefresh(ValueError):
    pass


class Guardian:
    def __init__(
        self, store, discover=monitoring.discover, startup=None, notify=None, *, wheel_root=None
    ):
        self.store = store
        self.discover = discover
        self.approvals = Approvals(store, discover)
        self.maintenance = Maintenance(self, wheel_root)
        self.partials = PartialRecovery(self)
        self.planner = Planner(self)
        self.chat = Conversation(self)
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.startup = startup
        self.notify = notify
        self.background = Background(self)
        self.job = None
        self.last_error = None
        self.last_prune = 0

    @contextmanager
    def gate(self):
        if not self.lock.acquire(False):
            raise Busy()
        try:
            yield
        finally:
            self.lock.release()

    def configure(self, s):
        with self.gate():
            disks = self.discover()
            old = self.store.settings()
            for w in s.drives:
                d = disks.get(w.drive)
                if not d or d.volume != w.volume:
                    if old and w in old.drives:
                        continue
                    raise ValueError("Reconnect the selected volume")
                w.limits(d.total)
                if w.destination:
                    dst = disks.get(w.destination)
                    if not dst or dst.volume != w.destination_volume or dst.volume == d.volume:
                        raise ValueError("Destination changed")
            if len(set(w.volume for w in s.drives)) != len(s.drives):
                raise ValueError("Duplicate volume")
            if self.startup and s.startup != bool(old and old.startup):
                self.startup(s.startup)
            self.store.save(s)
            self.background.due = None
            if self.background.tray:
                self.background.tray.show(s.tray)
            self.planner.clear()
            self.maintenance.clear()
            self.partials.clear()
            self.chat.clear()
            self.store.prune(s.retention)
            self.observe(s, disks)
            self.wake.set()

    def watch(self, drive):
        s = self.store.settings()
        if not s:
            raise ValueError("Complete setup first")
        for w in s.drives:
            if w.drive == drive:
                d = self.discover().get(drive)
                if not d or d.volume != w.volume:
                    raise ValueError("Volume disconnected or replaced")
                return s, w, d
        raise ValueError("Not monitored")

    def observe(self, s, disks):
        pending_volumes = {p["volume"] for p in self.store.pending()}
        for w in s.drives:
            m = self.store.monitor(w.volume)
            d = disks.get(w.drive)
            try:
                m.sample(w, d, w.volume in pending_volumes)
            except ValueError:
                m.change(S.ERROR)
            if m.state != S.ERROR:
                self.store.sample(d)
            self.store.persist(w.volume, m)
        self.store.set("last_capacity_check", time.time())

    def perform_approved_cache_maintenance(self, s, w, d, m, trace):
        if not (
            s.auto_index_cleanup
            and m.low
            and m.state == S.INVESTIGATING
            and time.time() - m.maintenance > s.cooldown * 60
        ):
            return d
        if not self.store.path.resolve().is_relative_to(d.root) or self.store.settings() != s:
            return d
        m.maintenance = time.time()
        if not self.store.rows("SELECT 1 FROM file_index WHERE volume=? LIMIT 1", w.volume):
            return d
        m.change(S.EXECUTING)
        self.store.persist(w.volume, m)
        self.store.event(
            "policy", trace, classification="A", action="purge_local_metadata_index", volume=w.volume
        )
        with self.store.tx() as db:
            count = db.execute("DELETE FROM file_index WHERE volume=?", (w.volume,)).rowcount
        m.change(S.VERIFYING)
        self.store.persist(w.volume, m)
        with self.store.lock:
            self.store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if self.store.rows("SELECT 1 FROM file_index WHERE volume=? LIMIT 1", w.volume):
            raise ValueError("Index verification failed")
        after = self.watch(w.drive)[2]
        self.store.event(
            "index_maintenance",
            trace,
            entries=count,
            before=d.free,
            after=after.free,
            observed_delta=after.free - d.free,
        )
        return after

    def investigate(self, drive, reason="manual", direct=None):
        s, w, d = self.watch(drive)
        v = w.volume
        m = self.store.monitor(v)
        m.sample(w, d)
        m.change(S.INVESTIGATING)
        trace = uid()
        self.job = dict(id=trace, drive=drive, reason=reason)
        self.last_error = None
        self.store.persist(v, m)
        self.store.event("investigation_started", trace, reason=reason, free=d.free, drive=drive)
        try:
            cursor = self.store.get("cursor:" + v) if self.store.get("cycle:" + v) else None
            result = scan(
                d,
                s.scan_entries,
                s.scan_seconds,
                s.scan_rate,
                self.cancel,
                cursor,
                [p for p in [self.store.path.parent] if p.is_relative_to(d.root)],
                direct=direct,
            )
            if self.cancel.is_set():
                raise ScanCancelled()
            after = self.watch(drive)[2]
            if direct and (str(direct) not in result.enumerated or not result.complete):
                self.store.event("refresh_incomplete", trace, skipped=dict(result.skipped))
                raise IncompleteRefresh(
                    "Folder refresh incomplete. Previous index preserved. Run a regular investigation."
                )
            data = result.summary() | summarize(result.items)
            previous = self.store.reports(v, 12)
            # Directory comparisons also work when the rest of the disk is only partially covered.
            with self.store.tx():
                deltas = self.store.measure_folders(v, result)
                growth = (
                    compare(data, previous[0])
                    if previous
                    and direct is None
                    and result.complete
                    and previous[0].get("complete")
                    and not cursor
                    and not previous[0]["continuation"]
                    and not result.cursor
                    and not previous[0]["remaining"]
                    else {}
                )
                growth["folders"] = {k: n for k, (n, _) in deltas.items()}
                data.update(
                    baseline={k: at for k, (_, at) in deltas.items()},
                    reason=reason,
                    drive=drive,
                    before=d.free,
                    after=after.free,
                    growth=growth,
                    continuation=bool(cursor),
                )
                data["complete"] = data["complete"] and not cursor and not direct
                if direct:
                    data.update(folder=str(direct), remaining=len(cursor or []))
                history_data = history(self.store, v, w.limits(d.total)[0], disk=d)
                agent = Investigation(
                    self.store,
                    s,
                    w,
                    d,
                    history_data,
                    data,
                    sorted(result.items, key=lambda x: x.size, reverse=True)[:250],
                    trace,
                )
                # Routine scans are deterministic; inference is only requested from chat.
                answer = agent.ask("investigate", use_model=False)
                data["tools"] = [x.name for x in answer["evidence"]]
                data["reviewable"] = sum(x.size for x in agent.eligible)
                data["recurring"] = [
                    k
                    for k in growth.get("categories", {})
                    if "cache" in k.lower() and k in previous[0].get("growth", {}).get("categories", {})
                ]
                self.store.cache(v, result, trace, data, direct)
                if self.cancel.is_set():
                    raise ScanCancelled()
            if direct is None:
                m.investigated = time.time()
                if reason == "daily" or (s.daily and datetime.now().strftime("%H:%M") >= s.daily):
                    m.daily = datetime.now().date().isoformat()
            if reason in {"threshold", "daily"} and after.free < w.limits(after.total)[1]:
                receipt = self.maintenance.automatic(s, w, after, m, trace)
                if receipt is None:
                    after = self.perform_approved_cache_maintenance(s, w, after, m, trace)
                else:
                    after = self.watch(drive)[2]
            m.sample(w, after, any(x["volume"] == v for x in self.store.pending()))
            self.store.sample(after)
            self.store.event(
                "investigation_finished",
                trace,
                free=after.free,
                entries=result.entries,
                seconds=result.elapsed,
                complete=data["complete"],
                target_met=after.free >= w.limits(after.total)[1],
            )
            return True
        except ScanCancelled:
            self.store.event("cancelled", trace)
            m.sample(w, d, any(x["volume"] == v for x in self.store.pending()))
            return False
        except IncompleteRefresh:
            m.sample(w, d, any(x["volume"] == v for x in self.store.pending()))
            raise
        except Exception as exc:
            m.change(S.ERROR)
            self.last_error = type(exc).__name__
            self.store.event("investigation_error", trace, error=self.last_error)
            raise
        finally:
            self.store.persist(v, m)
            self.job = None

    def refresh(self, drive, identity, report):
        with self.gate():
            _, w, d = self.watch(drive)
            latest = self.store.reports(w.volume, 1)
            if not latest or latest[0]["id"] != report or not self.store.get("cycle:" + w.volume):
                raise ValueError("Run a fresh investigation first")
            folder = Path(self.store.item(w.volume, identity).path).parent
            check_path(d.root, folder)
            self.cancel.clear()
            return {"refreshed": self.investigate(drive, "folder", folder)}

    def start(self, drive):
        if not self.lock.acquire(False):
            raise Busy()
        try:
            self.watch(drive)
            self.cancel.clear()

            def run():
                try:
                    self.investigate(drive)
                except Exception as e:
                    self.last_error = type(e).__name__
                finally:
                    self.lock.release()

            threading.Thread(target=run, daemon=True).start()
        except BaseException:
            self.lock.release()
            raise

    def forecast_notice(self, s, w, m, forecast, clock):
        lead = w.warning_days
        if not lead or m.low:
            return
        days = forecast["trigger_days"]
        # Require a clear recovery in the outlook before sending a second advance warning.
        if forecast["status"] == "steady" or (
            forecast["consistent"] and (days is None or days > lead * 1.25)
        ):
            if m.warned:
                m.warned = False
                self.store.persist(w.volume, m)
            return
        now = time.time()
        if (
            m.warned
            or not forecast["consistent"]
            or days is None
            or not 0 < days <= lead
            or not s.notifications
            or quiet(s, clock)
            or self.background.until("alerts")
            or now - max(m.forecast_notified, m.notified) < s.notify_minutes * 60
        ):
            return
        m.warned = True
        m.forecast_notified = now
        label = f"Free space may reach your trigger within {lead} {'day' if lead == 1 else 'days'}."
        self.background.send(
            s,
            w,
            m,
            label,
            "See Overview.",
            kind_detail="forecast",
            days=round(days, 2),
            daily=forecast["daily"],
            anchors=forecast["anchors"],
            trigger=forecast["trigger"],
            free=forecast["free"],
        )

    def tick(self):
        with self.gate():
            s = self.store.settings()
            if not s:
                return
            self.chat.expire()
            if time.time() - self.last_prune > 3600:
                self.store.prune(s.retention)
                self.last_prune = time.time()
            if not s.monitoring:
                return
            self.cancel.clear()
            disks = self.discover()
            self.observe(s, disks)
            try:
                battery = psutil.sensors_battery() if s.battery_saver else None
                self.background.battery_hold = bool(battery and not battery.power_plugged)
            except (OSError, NotImplementedError):
                self.background.battery_hold = True
            for w in s.drives:
                if self.stop.is_set() or self.cancel.is_set():
                    break
                m = self.store.monitor(w.volume)
                if m.state == S.ERROR:
                    continue
                try:
                    self.check_watch(s, w, disks[w.drive], m)
                except (OSError, ValueError) as exc:
                    # A disappearing volume must not starve the rest of this pass.
                    self.last_error = type(exc).__name__
                    self.store.event("monitor_error", drive=w.drive, error=self.last_error)

    def check_watch(self, s, w, disk, m):
        now = datetime.now()
        clock = now.strftime("%H:%M")
        trigger = w.limits(disk.total)[0]
        h = history(self.store, w.volume, trigger, disk=disk)
        if (
            (m.low or h["sudden"])
            and s.notifications
            and not quiet(s, clock)
            and not self.background.until("alerts")
            and time.time() - m.notified >= s.notify_minutes * 60
        ):
            m.notified = time.time()
            label = "Low storage" if m.low else "Unusual storage growth"
            self.background.send(
                s,
                w,
                m,
                label,
                "Open DiskGuardian AI for details.",
                kind_detail="low" if m.low else "growth",
                trigger=trigger,
                free=disk.free,
            )
        if not h["sudden"]:
            self.forecast_notice(s, w, m, h["forecast"], clock)
        if self.stop.is_set() or self.background.battery_hold or self.background.until("scans"):
            return
        if m.due(s.cooldown):
            self.investigate(w.drive, "threshold")
        elif s.daily and clock >= s.daily and m.daily != now.date().isoformat():
            self.investigate(w.drive, "daily")

    def loop(self):
        due = 0
        while not self.stop.is_set():
            if time.time() >= due:
                self.background.due = None
                try:
                    self.tick()
                except Busy:
                    self.stop.wait(2)
                    continue
                except Exception as exc:
                    self.last_error = type(exc).__name__
                    self.store.event("monitor_error", error=self.last_error)
                self.background.due = next_check(self.store.settings(), time.time())
                due = self.background.due or time.time() + 60
            before = time.time()
            wait = min(15, max(0, due - before))
            if self.wake.wait(wait):
                self.wake.clear()
                due = 0
            elif time.time() < before or time.time() > before + wait + 30:
                # Fallback for clock changes or a long sleep without a tray window.
                due = 0
        self.background.due = None

    def overview(self):
        s = self.store.settings()
        disks = self.discover()
        data = []
        for d in disks.values():
            w = (
                next((w for w in s.drives if w.drive == d.drive and w.volume == d.volume), None)
                if s
                else None
            )
            info = dict(
                drive=d.drive,
                volume=d.volume,
                fs=d.fs,
                total=d.total,
                free=d.free,
                state="UNCONFIGURED",
                limits=None,
                history=None,
                reports=[],
            )
            if w:
                try:
                    limits = w.limits(d.total)
                    info.update(
                        state=self.store.monitor(w.volume).state,
                        limits=limits,
                        history=history(self.store, w.volume, limits[0], disk=d),
                        reports=self.store.reports(w.volume, 6),
                    )
                except ValueError:
                    info.update(state="ERROR")
            data.append(info)
        return dict(
            disks=data,
            settings=s or None,
            background=self.background.status(),
            defaults=Settings.model_construct(drives=[]).model_dump(),
            job=self.job,
            transfer=self.approvals.activity.snapshot(),
            error=self.last_error,
            key=bool(self.store.get("key")),
            pending=self.store.rows(
                "SELECT COUNT(*) AS n FROM proposals WHERE status='pending' AND at>?",
                time.time() - 86400,
            )[0]["n"],
            usage=self.store.rows("SELECT * FROM usage ORDER BY month DESC LIMIT 1"),
        )
