from backend.analysis import history
from backend.database import Store
from backend.monitoring import Disk, Monitor, State


def test_history_and_restart(tmp_path):
    p = tmp_path / "test.db"
    store = Store(p)
    assert history(store, "id", 10)["days"] is None
    for i in range(8):
        store.sample(Disk("C", tmp_path, "id", 100, 90 - i), 86400 * i)
    h = history(store, "id", 10, 7 * 86400)
    assert h["daily"] == 1 and h["days"] == 73 and h["changes"] == {"day": 1, "week": 7}
    store.sample(Disk("C", tmp_path, "id", 100, 40), 8 * 86400)
    assert history(store, "id", 10)["sudden"]
    store.persist("id", Monitor(State.INVESTIGATING, True))
    store.close()
    store = Store(p)
    assert store.monitor("id").state == State.ERROR and store.monitor("id").low
    store.prune(1)
    assert not history(store, "id", 10)["count"]
    store.close()
