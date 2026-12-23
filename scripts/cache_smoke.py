"""Exercise cache maintenance exclusively on synthetic files inside a new NTFS test root."""

from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path


def wheel(root, shard="a", package="demo", payload=b"example"):
    folder = root / (shard * 2) / "ab" / "01" / ("b" * 50)
    folder.mkdir(parents=True, exist_ok=True)
    wheel = folder / f"{package}-1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "x") as archive:
        for entry, body in (
            ("WHEEL", b"Wheel-Version: 1.0\nTag: py3-none-any\n"),
            ("METADATA", f"Name: {package}\nVersion: 1.0\n".encode()),
            ("RECORD", b"test"),
        ):
            archive.writestr(f"{package}-1.0.dist-info/{entry}", body)
        archive.writestr(f"{package}/example.txt", payload)
    record = dict(
        url=f"https://files.pythonhosted.org/packages/01/ab/{'a' * 60}/{package}-1.0.tar.gz",
        archive_info=dict(hashes={"sha256": "1" * 64}),
    )
    with wheel.with_name("origin.json").open("x") as out:
        json.dump(record, out)
    return wheel


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from backend.config import Settings, Watch
    from backend.database import Store
    from backend.maintenance import CacheDecision, InspectCache
    from backend.monitoring import Disk
    from backend.service import Guardian

    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve(strict=True)
        volume = base / "volume"
        cache = volume / "pip" / "Cache" / "wheels"
        selected = wheel(cache)
        other = wheel(cache, "c")
        original = other.read_bytes()
        db = Store(base / "isolated.sqlite")
        try:
            g = Guardian(db, lambda: {"C": Disk("C", volume, "test", 10000, 5000)}, wheel_root=cache)
            g.configure(
                Settings(
                    drives=[Watch(drive="C", volume="test", unit="%", trigger=10, target=20)],
                    monitoring=False,
                )
            )
            with g.gate():
                preview = g.maintenance.preview(
                    InspectCache(drive="C", volume="test", allow_local_read=True)
                )
                assert len(preview.wheels) == 2 and selected.exists()
                target = next(x for x in preview.wheels if x.path == str(selected))
                result = g.maintenance.decide(
                    CacheDecision(
                        preview=preview.id,
                        identity=target.identity,
                        action="remove_once",
                        confirmed=True,
                    )
                )
                assert result.status == "verified" and result.verified_logical == target.size
                assert result.observed_delta == 0 and not selected.exists()
                assert other.read_bytes() == original and selected.with_name("origin.json").is_file()
                assert not g.maintenance.state().rules
        finally:
            db.close()
        print("Passed isolated pip cache review, single-file cleanup and verification")


if __name__ == "__main__":
    run()
