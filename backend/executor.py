import hashlib
import os
import time
from pathlib import Path

from . import windows
from .config import unsafe
from .database import decode, encode, uid
from .monitoring import S
from .policy import assert_personal, classify, protected
from .scanner import Item, check_path
from .transfers import Cancelled, Journal, TransferActivity


def match(drives, letter, volume):
    d = drives.get(letter)
    if not d or d.volume != volume or d.fs.upper() != "NTFS":
        raise ValueError("Matching local NTFS drive required")
    return d


def current(watch, item, settings, drives):
    d = match(drives, watch.drive, watch.volume)
    p = Path(item.path)
    if classify(item, settings, d.root)[0] != "B":
        raise ValueError("Policy denies operation")
    if Item.read(p, check_path(d.root, p)) != item:
        raise ValueError("File changed. Scan again.")
    assert_personal(p, d.root)
    return d


def destination_budget(disk, settings, pending):
    trigger = next((w.limits(disk.total)[0] for w in settings.drives if w.volume == disk.volume), 0)
    reserved = sum(p["item"]["size"] for p in pending if p["target_volume"] == disk.volume)
    # Equality triggers a new low episode. Leave the destination strictly above its trigger.
    return trigger, reserved, max(0, disk.free - trigger - reserved - 1)


def validate_destination(dest, folder, disk, item, settings, pending=()):
    if protected(dest, settings) or unsafe(dest.name) or dest.name != Path(item.path).name:
        raise ValueError("Destination denied")
    if folder != disk.root / "DiskGuardian Transfers" or os.path.lexists(folder):
        check_path(disk.root, folder)
    if os.path.lexists(dest):
        raise ValueError("Destination already exists")
    if any(p["target_volume"] == disk.volume and Path(p["destination"]) == dest for p in pending):
        raise ValueError("Destination name reserved by a pending transfer")
    trigger, reserved, budget = destination_budget(disk, settings, pending)
    if item.size > budget or disk.free <= trigger + reserved:
        raise ValueError("Insufficient destination headroom")


def require_absent(path):
    # lexists() also returns False on access errors. Only a missing entry proves absence.
    try:
        os.lstat(path)
    except FileNotFoundError:
        return
    raise ValueError("Expected an absent file")


def digest(file, activity=None, phase=None):
    file.seek(0)
    hasher = hashlib.sha256()
    if activity:
        activity.update(phase, 0)
    while block := file.read(1024 * 1024):
        hasher.update(block)
        if activity:
            activity.update(phase, file.tell())
    return hasher.digest()


def copy_stream(src, dst, activity):
    activity.update("copying", 0)
    while block := src.read(1024 * 1024):
        if dst.write(block) != len(block):
            raise OSError("Short write")
        activity.update("copying", dst.tell())
    dst.flush()
    os.fsync(dst.fileno())


def verify_file_transfer(src, dst, expected, activity):
    value = digest(src, activity, "checking_source")
    if os.fstat(dst.fileno()).st_size != expected or value != digest(dst, activity, "checking_copy"):
        raise ValueError("Integrity check failed")
    return value


def same_source(file, item):
    s = os.fstat(file.fileno())
    if (f"{s.st_dev}:{s.st_ino}", s.st_size, s.st_mtime_ns, s.st_nlink) != (
        item.identity,
        item.size,
        item.mtime_ns,
        1,
    ):
        raise ValueError("Approved source changed")
    windows.verify_handle(windows.raw(file), Path(item.path))


def relocate_approved_file(
    item, dest, source, disk, remove, verify, record, recheck, activity, expected_digest=None
):
    p = Path(item.path)
    temp = dest.parent / (".guardian-" + uid() + ".partial")
    with windows.pin(source.root, p.parent), windows.exclusive(p, remove=remove) as src:
        same_source(src, item)
        recheck()
        record("preparing", partial=str(temp))
        dest.parent.mkdir(exist_ok=True)
        with windows.pin(disk.root, dest.parent), windows.exclusive(temp, new=True) as out:
            committed = False
            try:
                temp_stat = os.fstat(out.fileno())
                out_id = f"{temp_stat.st_dev}:{temp_stat.st_ino}"
                record("copying", identity=out_id)
                copy_stream(src, out, activity)
                verify()
                checksum = verify_file_transfer(src, out, item.size, activity)
                if expected_digest is not None and checksum != expected_digest:
                    raise ValueError("Content differs from the original verified transfer")
                windows.preserve(src, out)
                os.fsync(out.fileno())
                same_source(src, item)
                recheck()
                record("copy_verified", digest=checksum)
                activity.update("finalizing", item.size)
                windows.commit(out, dest)
                committed = True
                os.fsync(out.fileno())
                recheck()
                windows.verify_handle(windows.raw(out), dest)
                st = os.fstat(out.fileno())
                if st.st_size != item.size or st.st_nlink != 1:
                    raise ValueError("Destination changed")
                committed_identity = f"{st.st_dev}:{st.st_ino}"
                if committed_identity != out_id:
                    raise ValueError("Destination identity changed")
                record("destination_committed")
                same_source(src, item)
                if remove:
                    record("removal_requested")
                    recheck()
                    same_source(src, item)
                    windows.verify_handle(windows.raw(out), dest)
                    windows.dispose(src)
            except BaseException:
                if not committed:
                    try:
                        windows.dispose(out)
                    except OSError:
                        record("partial_retained")
                raise
    if remove:
        with windows.pin(source.root, p.parent):
            require_absent(p)
    receipt = Item.read(dest, check_path(disk.root, dest))
    if receipt.identity != committed_identity or receipt.size != item.size:
        raise ValueError("Destination receipt unavailable. Review both locations.")
    record("receipt_confirmed")
    return receipt


class Approvals:
    """The caller holds the application job lock across policy checks and execution."""

    def __init__(self, store, discover):
        self.store = store
        self.discover = discover
        self.activity = TransferActivity()

    def propose(
        self,
        w,
        item,
        letter,
        remove,
        restore=None,
        trace=None,
        plan_id=None,
        expected_target=None,
        return_of=None,
    ):
        s = self.store.settings()
        if not s or (w not in s.drives and not restore):
            raise ValueError("Finish setup")
        drives = self.discover()
        source = current(w, item, s, drives)
        disk = drives.get(letter)
        if not disk or disk.volume == source.volume:
            raise ValueError("Choose another connected drive")
        disk = match(drives, letter, expected_target or disk.volume)
        if plan_id:
            windows.check_metadata(Path(item.path))
        if w.destination == letter and disk.volume != w.destination_volume:
            raise ValueError("Preferred drive changed")
        dest = Path(restore) if restore else disk.root / "DiskGuardian Transfers" / Path(item.path).name
        action = "move" if remove else "copy"
        data = dict(
            item=item.json(),
            drive=w.drive,
            destination=str(dest),
            target=letter,
            target_volume=disk.volume,
            action=action,
            classification="B",
            impact=item.size if remove else 0,
            reason="Selected for review from the local index"
            if not restore
            else "Return a verified transfer to its former location",
            restore=bool(restore),
            trace=trace,
            plan_id=plan_id,
            return_of=return_of,
        )
        if plan_id:
            data["reason"] = "Selected from the recovery plan for this drive’s configured target"
        pending = self.store.pending()
        for old in pending:
            if (
                old["item"] == data["item"]
                and old["destination"] == str(dest)
                and old["action"] == action
                and old["target_volume"] == disk.volume
                and old["volume"] == source.volume
            ):
                if plan_id:
                    raise ValueError("This file is already awaiting review")
                return old["id"]
            if old["item"]["identity"] == item.identity and old["volume"] == source.volume:
                raise ValueError("Review or reject the existing proposal for this file first")
        if len(pending) >= 500:
            raise ValueError("Review outstanding operations first")
        validate_destination(dest, dest.parent, disk, item, s, pending)
        key = uid()
        with self.store.tx() as db:
            db.execute(
                "INSERT INTO proposals VALUES(?,?,?,'pending',?)",
                (key, time.time(), w.volume, encode(data)),
            )
            self.store.event(
                "proposal",
                key,
                action=action,
                classification="B",
                impact=data["impact"],
                investigation=trace,
                plan=plan_id,
            )
            monitor = self.store.monitor(w.volume)
            if monitor.state != S.UNCONFIGURED:
                monitor.change(S.AWAITING_APPROVAL)
                self.store.persist(w.volume, monitor)
        return key

    def read(self, key):
        rows = self.store.rows("SELECT * FROM proposals WHERE id=?", key)
        if not rows:
            raise ValueError("Unknown operation")
        row = rows[0]
        data = decode(row["data"])
        return (
            row,
            data,
            Item(**(data["item"] | {k: int(data["item"][k]) for k in ("mtime_ns", "created_ns")})),
        )

    def restore_supported_operation(self, key):
        row, data, item = self.read(key)
        if row["status"] != "verified" or data["action"] != "move" or data["restore"]:
            raise ValueError("No reversible move")
        if not any(
            w.volume == row["volume"] and w.drive == data["drive"] for w in self.store.settings().drives
        ):
            raise ValueError("Original watch required")
        # Restore uses the identity of the verified copy, never a matching name alone.
        w = next(w for w in self.store.settings().drives if w.volume == row["volume"]).model_copy(
            update={
                "volume": data["target_volume"],
                "drive": data["target"],
                "destination": data["drive"],
                "destination_volume": row["volume"],
            }
        )
        return self.propose(w, Item(**data["receipt"]), data["drive"], True, item.path, return_of=key)

    def decide(self, key, decision):
        row, data, item = self.read(key)
        s = self.store.settings()
        if not s or row["status"] not in ("pending", "skipped"):
            raise ValueError("No pending approval")
        if time.time() - row["at"] >= 86400:
            decision = "expired"
        if decision not in {
            "approved",
            "rejected",
            "skipped",
            "protect_file",
            "protect_folder",
            "expired",
        }:
            raise ValueError("Unsupported decision")
        if decision == "approved" and row["status"] != "pending":
            raise ValueError("Re-propose skipped operations")
        with self.store.tx() as db:
            status = "executing" if decision == "approved" else decision
            db.execute("UPDATE proposals SET status=? WHERE id=?", (status, key))
            self.store.event("decision", key, decision=decision)
            if decision.startswith("protect"):
                s.protected.append(
                    str(Path(item.path).parent) if decision == "protect_folder" else item.path
                )
                self.store.save(type(s).model_validate(s.model_dump()))
        if decision != "approved":
            return status
        v = row["volume"]
        m = self.store.monitor(v)
        journal = Journal(self.store, key)
        self.activity.start(key, item.size)
        try:
            w = next((w for w in s.drives if w.volume == v and w.drive == data["drive"]), None)
            monitored = w is not None
            expected_digest = None
            if data["restore"]:
                if not data.get("return_of"):
                    raise ValueError("Request a fresh return review")
                original, prior, initial = self.read(data["return_of"])
                if (
                    original["status"] != "verified"
                    or original["volume"] != data["target_volume"]
                    or prior.get("receipt") != vars(item)
                    or initial.path != data["destination"]
                ):
                    raise ValueError("Original transfer receipt changed")
                proof = self.store.rows(
                    "SELECT digest FROM transfer_journal WHERE operation=?", original["id"]
                )
                if proof:
                    expected_digest = proof[0]["digest"]
                base = next(w for w in s.drives if w.volume == data["target_volume"])
                w = w or base.model_copy(update={"volume": v, "drive": data["drive"]})
            if not w:
                raise ValueError("Drive no longer watched")
            drives = self.discover()
            source = current(w, item, s, drives)
            disk = match(drives, data["target"], data["target_volume"])
            dest = Path(data["destination"])
            validate_destination(dest, dest.parent, disk, item, s, self.store.pending())
            if data["restore"]:
                if classify(Item(**(vars(item) | {"path": str(dest)})), s, disk.root)[0] != "B":
                    raise ValueError("Restore denied")
                assert_personal(dest, disk.root)
            elif dest.parent != disk.root / "DiskGuardian Transfers":
                raise ValueError("Invalid destination")
            if monitored:
                if m.state in (S.ERROR, S.UNCONFIGURED):
                    m.sample(w, source)
                m.change(S.AWAITING_APPROVAL)
                m.change(S.EXECUTING)
                self.store.persist(v, m)

            def verify():
                if not monitored:
                    return
                m.change(S.VERIFYING)
                self.store.persist(v, m)

            def recheck():
                attached = self.discover()
                match(attached, source.drive, source.volume)
                live = match(attached, disk.drive, disk.volume)
                trigger, reserved, _ = destination_budget(live, s, self.store.pending())
                if live.free <= trigger + reserved:
                    raise ValueError("Destination headroom changed")

            receipt = relocate_approved_file(
                item,
                dest,
                source,
                disk,
                data["action"] == "move",
                verify,
                journal.record,
                recheck,
                self.activity,
                expected_digest,
            )
            data["receipt"] = vars(receipt)
            after = match(self.discover(), w.drive, w.volume)
            if monitored:
                m.sample(w, after)
                self.store.sample(after)
            data.update(
                before=source.free,
                after=after.free,
                verified_logical=data["impact"],
                free_delta=after.free - source.free,
            )
            status = "verified"
        except Cancelled:
            status = "cancelled"
            m.change(S.ERROR)
            data["error"] = "Cancelled before finalization. Source retained."
        except Exception as e:
            started = self.store.rows("SELECT 1 FROM transfer_journal WHERE operation=?", key)
            status = "expired" if isinstance(e, ValueError) and not started else "failed"
            data["error"] = (
                str(e)[:160]
                if isinstance(e, ValueError)
                else f"{type(e).__name__} (Windows {getattr(e, 'winerror', None)})"
            )
            m.change(S.ERROR)
        finally:
            self.activity.finish()
        with self.store.tx() as db:
            db.execute("UPDATE proposals SET status=?,data=? WHERE id=?", (status, encode(data), key))
            if status == "verified" and data["action"] == "move":
                db.execute("DELETE FROM file_index WHERE volume=? AND id=?", (v, item.identity))
            if monitored:
                self.store.persist(v, m)
            self.store.event(
                "action_result",
                key,
                status=status,
                logical=data.get("verified_logical"),
                free_delta=data.get("free_delta"),
                error=data.get("error"),
            )
        return status
