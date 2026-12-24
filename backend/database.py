"""All mutations serialize on one connection. Never replay execution after a crash."""

import json
import logging
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from .config import Settings
from .monitoring import Monitor, State
from .scanner import Item


def uid():
    return uuid.uuid4().hex


def encode(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def decode(s):
    return json.loads(s)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.series = {}
        self._log_buffer: list[str] = []
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_name("schema.sql").read_text())
        with self.tx() as db:
            # Additive migration for 0.1/0.2. Keep older rows available until a fresh scan.
            columns = {row["name"] for row in db.execute("PRAGMA table_info(file_index)")}
            for column in ("cycle", "parent", "extension"):
                if column not in columns:
                    db.execute(f"ALTER TABLE file_index ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            db.execute("CREATE INDEX IF NOT EXISTS by_path ON file_index(volume,path)")
            db.execute("CREATE INDEX IF NOT EXISTS by_parent ON file_index(volume,parent)")
            db.execute(
                "CREATE INDEX IF NOT EXISTS by_group ON file_index(volume,cycle,size DESC,extension)"
            )
            for row in db.execute("SELECT id FROM proposals WHERE status='executing'").fetchall():
                self.event("interrupted", row["id"], review_destination=True)
            db.execute("UPDATE proposals SET status='interrupted' WHERE status='executing'")
            for row in db.execute(
                "SELECT id FROM proposals WHERE json_extract(data,'$.partial_recovery.status')='executing'"
            ).fetchall():
                db.execute(
                    "UPDATE proposals SET data=json_set(data,'$.partial_recovery.status','interrupted') WHERE id=?",
                    (row["id"],),
                )
                self.event("partial_interrupted", row["id"])
            for row in db.execute("SELECT id FROM cache_receipts WHERE status='executing'").fetchall():
                self.event("cache_interrupted", row["id"])
            db.execute("UPDATE cache_receipts SET status='interrupted' WHERE status='executing'")
            for row in db.execute("SELECT key,value FROM kv WHERE key LIKE 'monitor:%'").fetchall():
                m = decode(row["value"])
                if m["state"] in ("INVESTIGATING", "EXECUTING", "VERIFYING"):
                    m.update(state="ERROR", investigated=0)
                    db.execute("UPDATE kv SET value=? WHERE key=?", (encode(m), row["key"]))
                    self.event("interrupted_monitor", volume=row["key"].split(":")[1])

    @contextmanager
    def tx(self):
        with self.lock:
            nested = self.db.in_transaction
            if not nested:
                self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
                if not nested:
                    self.db.commit()
            except BaseException:
                if not nested:
                    self._log_buffer.clear()
                    self.db.rollback()
                raise
            if not nested:
                # A failed batch must not leave phantom proposals in the rotating log.
                pending, self._log_buffer = self._log_buffer, []
                for entry in pending:
                    logging.getLogger("diskguardian").info(entry)

    def rows(self, sql, *args):
        with self.lock:
            return [dict(x) for x in self.db.execute(sql, args)]

    def get(self, key, default=None):
        rows = self.rows("SELECT value FROM kv WHERE key=?", key)
        return decode(rows[0]["value"]) if rows else default

    def set(self, key, val):
        with self.tx() as db:
            db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, encode(val)))

    def event(self, kind, trace="", **fields):
        now = time.time()
        with self.tx() as db:
            db.execute("INSERT INTO events VALUES(?,?,?,?)", (now, kind, trace, encode(fields)))
            self._log_buffer.append(encode({"at": now, "kind": kind, "trace": trace}))

    def settings(self):
        value = self.get("settings")
        return Settings.model_validate(value) if value else None

    def save(self, s: Settings):
        old = self.settings()
        with self.tx() as db:
            for w in s.drives:
                previous = next((x for x in old.drives if x.same_scope(w)), None) if old else None
                if not previous:
                    self.set("monitor:" + w.volume, asdict(Monitor()))
                elif previous.warning_days != w.warning_days:
                    monitor = self.monitor(w.volume)
                    monitor.warned = False
                    self.persist(w.volume, monitor)
            db.execute("UPDATE proposals SET status='expired' WHERE status IN ('pending','skipped')")
            for rule in db.execute("SELECT id,drive,volume FROM cache_rules WHERE active=1").fetchall():
                watch = next(
                    (w for w in s.drives if w.volume == rule["volume"] and w.drive == rule["drive"]),
                    None,
                )
                if (
                    not watch
                    or not old
                    or not any(x.same_scope(watch) for x in old.drives)
                    or old.protected != s.protected
                ):
                    db.execute("UPDATE cache_rules SET active=0 WHERE id=?", (rule["id"],))
                    self.event("cache_rule_suspended", rule["id"], reason="scope_changed")
            self.set("settings", s.model_dump())
            self.set("settings_version", uid())
            for row in db.execute(
                "SELECT key FROM kv WHERE key LIKE 'cursor:%' OR key LIKE 'cursor_at:%'"
            ).fetchall():
                if row["key"].split(":", 1)[1] not in {w.volume for w in s.drives}:
                    db.execute("DELETE FROM kv WHERE key=?", (row["key"],))
            self.event(
                "configuration",
                changed=[
                    k for k, v in s.model_dump().items() if not old or getattr(old, k) != getattr(s, k)
                ],
                drives=[w.model_dump() for w in s.drives],
                auto_index_cleanup=s.auto_index_cleanup,
                provider=s.provider,
                consent=s.cloud_consent,
                protected_count=len(s.protected),
            )

    def monitor(self, volume):
        fields = self.get("monitor:" + volume)
        return Monitor(**(fields | {"state": State(fields["state"])})) if fields else Monitor()

    def persist(self, v, m):
        self.set("monitor:" + v, asdict(m))

    def sample(self, d, at=None):
        with self.tx() as db:
            db.execute(
                "INSERT INTO samples VALUES(?,?,?,?)",
                (d.volume, time.time() if at is None else at, d.total, d.free),
            )

    def measure_folders(self, v, scan):
        # Compare only direct files from folders fully enumerated in one pass.
        current = {path: (0, 0) for path in scan.enumerated}
        for x in scan.items:
            parent = str(Path(x.path).parent)
            if parent in scan.enumerated:
                size, count = current.get(parent, (0, 0))
                current[parent] = (size + x.size, count + 1)
        growth = {}
        now = time.time()
        with self.tx() as db:
            for path, (size, count) in current.items():
                last = db.execute(
                    "SELECT size,at FROM folder_samples WHERE volume=? AND path=?", (v, path)
                ).fetchone()
                if not last and not count:
                    continue
                if last and size > last["size"]:
                    growth[path] = (size - last["size"], last["at"])
                db.execute(
                    "INSERT OR REPLACE INTO folder_samples VALUES(?,?,?,?,?)",
                    (v, path, now, size, count),
                )
        return dict(sorted(growth.items(), key=lambda pair: pair[1][0], reverse=True)[:24])

    def cache(self, v, scan, trace, summary, direct=None):
        """Update changed rows only. Unseen prior-cycle rows cannot enter a current review."""
        now = time.time()
        with self.tx() as db:
            resume = direct is not None or self.get("cursor:" + v)
            cycle = (self.get("cycle:" + v) if resume else None) or trace
            self.set("cycle:" + v, cycle)
            stats = dict(new=0, changed=0, unchanged=0, retired=0)
            for parent in scan.restarted:
                stats["retired"] += db.execute(
                    "DELETE FROM file_index WHERE volume=? AND parent=?", (v, parent)
                ).rowcount
            keep = []
            for x in scan.items:
                path = Path(x.path)
                data = encode(asdict(x))
                row = db.execute(
                    "SELECT data,parent FROM file_index WHERE volume=? AND id=?", (v, x.identity)
                ).fetchone()
                if row and row["data"] == data and row["parent"]:
                    keep.append((now, cycle, v, x.identity))
                    stats["unchanged"] += 1
                    continue
                stats["changed" if row else "new"] += 1
                stats["retired"] += db.execute(
                    "DELETE FROM file_index WHERE volume=? AND path=? AND id<>?", (v, x.path, x.identity)
                ).rowcount
                db.execute(
                    """INSERT OR REPLACE INTO file_index
                    (volume,id,at,path,size,data,cycle,parent,extension) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (
                        v,
                        x.identity,
                        now,
                        x.path,
                        x.size,
                        data,
                        cycle,
                        str(path.parent),
                        path.suffix.casefold(),
                    ),
                )
            db.executemany("UPDATE file_index SET at=?,cycle=? WHERE volume=? AND id=?", keep)
            if direct is not None:
                if str(direct) not in scan.enumerated or scan.cursor or scan.skipped:
                    raise ValueError("Folder refresh incomplete. Previous index preserved.")
                observed = {x.identity for x in scan.items}
                stale = [
                    r["id"]
                    for r in db.execute(
                        "SELECT id FROM file_index WHERE volume=? AND parent=?", (v, str(direct))
                    )
                    if r["id"] not in observed
                ]
                db.executemany("DELETE FROM file_index WHERE volume=? AND id=?", ((v, k) for k in stale))
                stats["retired"] += len(stale)
            else:
                if not scan.cursor:
                    stats["retired"] += db.execute(
                        "DELETE FROM file_index WHERE volume=? AND cycle<>?", (v, cycle)
                    ).rowcount
                self.set("cursor:" + v, scan.cursor)
                self.set("cursor_at:" + v, now)
            stats["trimmed"] = db.execute(
                """DELETE FROM file_index WHERE rowid IN (SELECT rowid FROM file_index WHERE volume=?
                    ORDER BY (cycle=?) DESC,size DESC,id LIMIT -1 OFFSET 50000)""",
                (v, cycle),
            ).rowcount
            summary["index"] = stats
            db.execute("INSERT INTO reports VALUES(?,?,?,?)", (trace, now, v, encode(summary)))

    def items(self, v, q="", category="", limit=250, app=""):
        sql = "SELECT data FROM file_index WHERE volume=? AND cycle=?"
        args = [v, self.get("cycle:" + v, "")]
        if q:
            sql += " AND instr(lower(path),lower(?))>0"
            args.append(q)
        if category:
            sql += " AND json_extract(data,'$.category')=?"
            args.append(category)
        if app:
            sql += " AND json_extract(data,'$.app')=?"
            args.append(app)
        return [
            Item(**decode(r["data"]))
            for r in self.rows(sql + " ORDER BY size DESC,path,id LIMIT ?", *args, limit)
        ]

    def item(self, v, ident):
        result = self.rows(
            "SELECT data FROM file_index WHERE volume=? AND id=? AND cycle=?",
            v,
            ident,
            self.get("cycle:" + v, ""),
        )
        if not result:
            raise ValueError("File is no longer indexed")
        return Item(**decode(result[0]["data"]))

    def pending(self):
        """All current reservations, independent of the UI history page size."""
        return [
            decode(row["data"]) | {"id": row["id"], "volume": row["volume"]}
            for row in self.rows(
                "SELECT * FROM proposals WHERE status='pending' AND at>? ORDER BY at",
                time.time() - 86400,
            )
        ]

    def suppressed(self, volume):
        rows = self.rows(
            """SELECT DISTINCT json_extract(data,'$.item.identity') AS id
                          FROM proposals WHERE volume=? AND (status IN
                          ('rejected','skipped','interrupted','executing') OR (status='pending' AND at>?))""",
            volume,
            time.time() - 86400,
        )
        return {r["id"] for r in rows}

    def expire(self):
        with self.tx() as db:
            db.execute(
                "UPDATE proposals SET status='expired' WHERE status='pending' AND at<=?",
                (time.time() - 86400,),
            )
            if db.execute("SELECT changes()").fetchone()[0]:
                self.event("reviews_expired")

    def proposals(self, v=None):
        return [
            dict(id=r["id"], at=r["at"], status=r["status"], **decode(r["data"]))
            for r in self.rows(
                "SELECT * FROM proposals "
                + ("WHERE volume=? " if v else "")
                + "ORDER BY (status='pending') DESC,at DESC LIMIT 500",
                *([v] if v else []),
            )
        ]

    def reports(self, v, limit=10):
        return [
            dict(id=r["id"], at=r["at"], **decode(r["data"]))
            for r in self.rows("SELECT * FROM reports WHERE volume=? ORDER BY at DESC LIMIT ?", v, limit)
        ]

    def prune(self, days, erase=False):
        cutoff = time.time() - 86400 * days
        with self.tx() as db:
            for table, cap in dict(
                folder_samples=40000,
                events=12000,
                reports=400,
                samples=150000,
                file_index=120000,
                proposals=2000,
                searches=100,
                cache_receipts=500,
            ).items():
                condition = (
                    "status!='executing' AND " if table in {"proposals", "cache_receipts"} else ""
                )
                db.execute(f"DELETE FROM {table} WHERE {condition}at<?", (cutoff,))
                db.execute(
                    f"DELETE FROM {table} WHERE rowid IN (SELECT rowid FROM {table} WHERE {condition}1 ORDER BY at DESC LIMIT -1 OFFSET ?)",
                    (cap,),
                )
            db.execute(
                "UPDATE proposals SET status='expired' WHERE status IN ('pending','skipped') AND at<?",
                (time.time() - 86400,),
            )
            for row in db.execute(
                "SELECT key FROM kv WHERE key LIKE 'cursor_at:%' AND CAST(value AS REAL)<?", (cutoff,)
            ).fetchall():
                db.execute(
                    "DELETE FROM kv WHERE key IN (?,?)",
                    (row["key"], row["key"].replace("cursor_at:", "cursor:")),
                )
            self.series.clear()
            if erase:
                db.execute("DELETE FROM notes")
                db.execute("DELETE FROM searches")
                db.execute("DELETE FROM cache_rules")
                db.execute("DELETE FROM cache_receipts")
                db.execute("DELETE FROM kv WHERE key LIKE 'cursor:%' OR key LIKE 'cycle:%'")
                db.execute("DELETE FROM kv WHERE key IN ('alerts_seen','last_capacity_check')")
                self.event("history_erased")
        with self.lock:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self):
        with self.lock:
            self.db.close()
