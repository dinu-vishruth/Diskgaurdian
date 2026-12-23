from pathlib import Path

import pytest

from backend.config import Settings, Watch
from backend.monitoring import Disk, Monitor, S


def watch(**kw):
    return Watch(**({"drive": "C", "volume": "1", "unit": "%", "trigger": 10, "target": 20} | kw))


def disk(free):
    return Disk("C", Path("."), "1", 1000, free)


def test_latch_and_restart():
    w = watch()
    m = Monitor()
    assert m.state == S.UNCONFIGURED
    m.sample(w, disk(100))
    assert m.due(30)
    m.change(S.INVESTIGATING)
    m.investigated = 300
    m = Monitor(**vars(m))
    for n in (101, 98, 199):
        m.sample(w, disk(n))
        assert m.low and not m.due(30, 400)
    m.sample(w, disk(200))
    assert m.state == S.RECOVERED
    m.sample(w, None)
    assert not m.due(30)
    with pytest.raises(ValueError):
        m.change(S.EXECUTING)


def test_independent():
    settings = Settings(drives=[watch(), watch(drive="D", volume="2", unit="GB", trigger=1.1, target=2)])
    assert [w.limits(10**11) for w in settings.drives] == [
        (10**10, 2 * 10**10),
        (1100000000, 2000000000),
    ]
    with pytest.raises(ValueError):
        settings.drives[1].limits(1000)
    for kw in [
        dict(target=10),
        dict(target=101),
        dict(trigger=0),
        dict(trigger=None),
        dict(trigger=float("nan")),
    ]:
        with pytest.raises(ValueError):
            watch(**kw)
    with pytest.raises(ValueError):
        Settings(drives=[])
    with pytest.raises(ValueError):
        Settings(drives=[watch()], provider="groq", model="test")
