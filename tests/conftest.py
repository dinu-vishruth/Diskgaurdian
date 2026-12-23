import pytest

from backend.config import Settings
from backend.database import Store
from backend.monitoring import Disk


@pytest.fixture
def store(tmp_path):
    db = Store(tmp_path / "guardian.sqlite")
    yield db
    db.close()


@pytest.fixture
def disks(tmp_path):
    drives = {}
    for k in "CD":
        root = tmp_path / k
        root.mkdir()
        drives[k] = Disk(k, root, k + "-id", 1000, 500)
    (drives["C"].root / "Videos").mkdir()
    return drives


@pytest.fixture
def settings():
    return Settings(
        drives=[
            dict(
                drive="C",
                volume="C-id",
                unit="%",
                trigger=10,
                target=20,
                destination="D",
                destination_volume="D-id",
            )
        ]
    )
