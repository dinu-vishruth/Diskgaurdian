"""Read-only identification of a narrow subset of pip's default Windows wheel cache."""

from __future__ import annotations

import ctypes
import hashlib
import io
import json
import os
import re
import stat
import struct
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import windows
from .executor import same_source
from .policy import protected
from .scanner import Item, check_path, unsupported

# Current pip shard layout. A format change must fail closed.
SHARDS = (r"[0-9a-f]{2}",) * 3 + (r"[0-9a-f]{50}",)
WHEEL = re.compile(
    r"([a-zA-Z0-9][a-zA-Z0-9_.]{0,99})-([0-9][a-zA-Z0-9.]{0,49})-(?:[0-9][a-zA-Z0-9_.]*-)?[a-zA-Z0-9_.]+-[a-zA-Z0-9_.]+-[a-zA-Z0-9_.]+\.whl"
)
SOURCE = re.compile(
    r"https://files\.pythonhosted\.org/packages/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}/([a-zA-Z0-9_.-]+)\.(?:tar\.gz|zip)"
)
MAX_FILE = 256 * 1024**2
MAX_BATCH = 512 * 1024**2


def default_wheels():
    # Never use PATH, pip environment overrides, or a caller-supplied API path.
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x1C, None, 0, buf) != 0:
        return None
    base = Path(buf.value)
    if not base.is_absolute() or len(base.drive) != 2:
        return None
    return base / "pip" / "Cache" / "wheels"


class Limited(Exception):
    pass


class Budget:
    def __init__(self, g, s):
        self.g = g
        self.start = time.monotonic()
        self.seconds = s.scan_seconds
        self.rate = s.comparison_mib_s * 1024**2
        self.read = 0
        self.entries = 0
        self.max_entries = s.scan_entries
        self.scan_rate = s.scan_rate

    def check(self):
        if (
            self.g.stop.is_set()
            or self.g.cancel.is_set()
            or time.monotonic() - self.start >= self.seconds
        ):
            raise Limited()

    def pace(self):
        elapsed = time.monotonic() - self.start
        self.g.cancel.wait(
            max(
                0, min(self.seconds, max(self.entries / self.scan_rate, self.read / self.rate)) - elapsed
            )
        )
        self.check()

    def entry(self):
        if self.entries >= self.max_entries:
            raise Limited()
        self.entries += 1
        if self.entries % 16 == 0:
            self.pace()
        self.check()

    def digest(self, f, n):
        if self.read + n > MAX_BATCH:
            raise Limited()
        f.seek(0)
        h = hashlib.sha256()
        while n:
            chunk = f.read(min(n, 256 * 1024))
            if not chunk:
                raise ValueError("Incomplete cache entry")
            n -= len(chunk)
            self.read += len(chunk)
            h.update(chunk)
            self.pace()
        return h.hexdigest()


@dataclass(frozen=True)
class Proof:
    item: Item
    origin: Item
    digest: str
    origin_digest: str
    root_id: str
    package: str
    version: str


def require(ok):
    if not ok:
        raise ValueError("Unsupported or changed pip cache entry")


def root_identity(disk, root, s):
    if (
        not root
        or disk.fs.upper() != "NTFS"
        or not root.is_relative_to(disk.root)
        or root == disk.root
        or protected(root, s)
    ):
        raise ValueError("Default pip wheel cache is outside this watch or protected")
    st = check_path(disk.root, root)
    require(stat.S_ISDIR(st.st_mode) and st.st_ino and st.st_dev == os.lstat(disk.root).st_dev)
    return f"{st.st_dev}:{st.st_ino}"


def candidates(disk, root, s, budget, excluded):
    def visit(folder, depth):
        # Walk only exact pip shards, pinning the ancestors across each enumeration.
        with windows.pin(disk.root, folder), os.scandir(folder) as listing:
            for entry in listing:
                budget.entry()
                p = Path(entry.path)
                if protected(p, s):
                    excluded["protected"] += 1
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                    if unsupported(st):
                        excluded["unsupported"] += 1
                        continue
                    if depth < len(SHARDS):
                        if stat.S_ISDIR(st.st_mode) and re.fullmatch(SHARDS[depth], entry.name):
                            yield from visit(p, depth + 1)
                    elif WHEEL.fullmatch(entry.name) and stat.S_ISREG(st.st_mode):
                        yield p
                    elif entry.name != "origin.json":
                        excluded["other"] += 1
                except (OSError, ValueError):
                    excluded["inaccessible"] += 1

    yield from visit(root, 0)


def metadata(disk, p, s):
    require(not protected(p, s))
    item = Item.read(p, check_path(disk.root, p))
    # Only normal/archive/not-content-indexed files. Reject sparse, hidden, cloud and other special files.
    require(
        item.links == 1
        and int(item.identity.split(":")[1])
        and item.size > 0
        and not item.attrs & ~0x20A0
    )
    windows.check_metadata(p)
    return item


def source_record(raw, name, version):
    try:
        obj = json.loads(raw)
        require(isinstance(obj, dict) and set(obj) == {"url", "archive_info"})
        archive = obj["archive_info"]
        require(isinstance(archive, dict) and isinstance(archive.get("hashes"), dict))
        digest = archive["hashes"].get("sha256")
        require(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest))
        require(archive.get("hash", "sha256=" + digest) == "sha256=" + digest)
        match = SOURCE.fullmatch(obj["url"])
        require(match and normalize(match[1]) == normalize(f"{name}-{version}"))
    except (TypeError, KeyError, RecursionError, UnicodeError) as exc:
        raise ValueError("Unrecognized source record") from exc


def normalize(value):
    return re.sub("[-_.]+", "-", value.casefold())


def check_archive(f, size, name, version):
    """Bound the central directory before parsing. Never extract, import or decompress wheel entries."""
    require(size >= 22)
    f.seek(size - 22)
    end = f.read(22)
    require(len(end) == 22)
    magic, disk, first, n, count, total, offset, comment = struct.unpack("<4s4H2LH", end)
    require(
        magic == b"PK\x05\x06"
        and disk == first == comment == 0
        and 3 <= n == count <= 4096
        and 0 < total <= 1024**2
        and offset + total + 22 == size
    )
    # Use a bounded in-memory copy of the central directory. No zip entry data is loaded.
    f.seek(0)
    require(f.read(4) == b"PK\x03\x04")
    f.seek(offset)
    central = f.read(total)
    require(
        len(central) == total
        and central.startswith(b"PK\x01\x02")
        and b"PK\x05\x06" not in central
        and b"PK\x06\x07" not in central
    )
    try:
        with zipfile.ZipFile(io.BytesIO(central + end)) as archive:
            names = archive.namelist()
            require(len(names) == count and len(set(names)) == count)
            prefix = f"{name}-{version}.dist-info/"
            require(all(prefix + x in names for x in ("METADATA", "WHEEL", "RECORD")))
    except (zipfile.BadZipFile, NotImplementedError, struct.error, OverflowError) as exc:
        raise ValueError("Unrecognized wheel archive") from exc


@contextmanager
def verified(disk, root, p, s, budget, *, remove=False, expected=None, rule=None):
    """Keep the wheel, source record and all ancestors pinned until the operation completes."""
    budget.check()
    root_id = root_identity(disk, root, s)
    parts = p.relative_to(root).parts
    require(
        len(parts) == 5 and all(re.fullmatch(rx, v) for rx, v in zip(SHARDS, parts[:4], strict=True))
    )
    match = WHEEL.fullmatch(p.name)
    require(
        match
        and not re.search("password|secret|credential|private[_.]?key|wallet|token|id_rsa", p.name, re.I)
    )
    name, version = match.groups()
    record = p.with_name("origin.json")
    with windows.pin(disk.root, p.parent):
        item = metadata(disk, p, s)
        origin = metadata(disk, record, s)
        require(item.size <= MAX_FILE and origin.size <= 16384 and item.identity != origin.identity)
        if expected:
            require((item, origin, root_id) == (expected.item, expected.origin, expected.root_id))
        if rule:
            require((item.path, item.size, root_id) == (rule["path"], rule["size"], rule["root_id"]))
        with windows.exclusive(record) as meta, windows.exclusive(p, remove=remove) as handle:
            same_source(meta, origin)
            same_source(handle, item)
            raw = meta.read(origin.size)
            require(len(raw) == origin.size)
            source_record(raw, name, version)
            if rule:
                require(hashlib.sha256(raw).hexdigest() == rule["origin"])
            check_archive(handle, item.size, name, version)
            digest = budget.digest(handle, item.size)
            same_source(meta, origin)
            same_source(handle, item)
            require(root_id == root_identity(disk, root, s))
            yield (
                Proof(item, origin, digest, hashlib.sha256(raw).hexdigest(), root_id, name, version),
                handle,
            )
