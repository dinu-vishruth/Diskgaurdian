"""Byte arithmetic only. Historical estimates are independent of inference."""

import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from .scanner import Item


def top(data, n=24):
    return dict(Counter(data).most_common(n))


def summarize(items: list[Item]):
    folders = Counter()
    apps = Counter()
    cats = Counter()
    counts = Counter()
    groups = defaultdict(list)
    for x in items:
        folder = str(Path(x.path).parent)
        folders[folder] += x.size
        counts[folder] += 1
        if x.app:
            apps[x.app] += x.size
        cats[x.category] += x.size
        if x.size and x.links == 1:
            groups[(x.size, Path(x.path).suffix.lower())].append(x.identity)
    return dict(
        folders=top(folders),
        counts={k: counts[k] for k in top(folders)},
        apps=top(apps),
        categories=dict(cats.most_common()),
        duplicates=[ids[:12] for ids in groups.values() if len(ids) > 1][:100],
    )


def compare(current, previous):
    out = {}
    for key in ("folders", "apps", "categories"):
        data = current[key]
        prev = previous.get(key, {})
        out[key] = top({k: n - prev[k] for k, n in data.items() if k in prev and n > prev[k]})
    return out


def history(store, v, threshold, now=None):
    now = time.time() if now is None else now
    samples = store.rows("SELECT at,total,free FROM samples WHERE volume=? ORDER BY at", v)
    if not samples:
        return dict(points=[], changes={}, daily=None, days=None, sudden=False, count=0)
    last = samples[-1]
    same = [s for s in samples if s["total"] == last["total"]]
    changes = {}
    for name, span in dict(hour=3600, day=86400, week=604800, month=2592000).items():
        point = min(same, key=lambda s: abs(s["at"] - (now - span)))
        if abs(point["at"] - (now - span)) <= span * 0.15 and last["at"] - point["at"] >= span * 0.8:
            changes[name] = point["free"] - last["free"]
    daily = None
    days = None
    span = last["at"] - same[0]["at"]
    if len(same) >= 3 and span >= 86400:
        daily = round((same[0]["free"] - last["free"]) * 86400 / span, 2)
        if daily > 0:
            days = round(max(0, last["free"] - threshold) / daily, 2)
    rates = [
        (a["free"] - b["free"]) / (b["at"] - a["at"])
        for a, b in zip(same, same[1:])
        if b["at"] - a["at"] >= 1
    ]
    sudden = False
    if len(rates) >= 6:
        base = rates[-30:-1]
        median = statistics.median(base)
        mad = statistics.median(abs(x - median) for x in base)
        sudden = rates[-1] > max(0, median + 6 * mad, 3 * median)
    stride = max(1, (len(same) + 238) // 240)
    return dict(
        points=same[:-1:stride] + [last],
        changes=changes,
        daily=daily,
        days=days,
        sudden=sudden,
        count=len(same),
    )
