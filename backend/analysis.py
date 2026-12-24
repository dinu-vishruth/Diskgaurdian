"""Byte arithmetic only. Historical estimates are independent of inference."""

import math
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from .forecast import DAY, predict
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


def history(store, v, threshold, now=None, *, disk=None):
    now = time.time() if now is None else now
    with store.lock:
        return _history(store, v, threshold, now, disk)


def _history(store, v, threshold, now, disk):
    # Indexed seeks keep the number of materialized rows bounded even at one check per minute.
    select = "SELECT at,total,free FROM samples WHERE volume=? AND at>=? AND at<=?"
    prior = select + " ORDER BY at DESC,rowid DESC LIMIT 1"
    following = select + " ORDER BY at,rowid LIMIT 1"
    latest = store.rows(prior, v, 0, now)

    def empty():
        f = predict([], disk.free, threshold, now) if disk else None
        return dict(
            points=[],
            changes={},
            daily=None,
            days=None,
            sudden=False,
            count=0,
            forecast=f.model_dump() if f else None,
        )

    if not latest or disk and (disk.volume != v or latest[0]["total"] != disk.total):
        return empty()
    last = latest[0]
    end = last["at"]
    # Keep only the expensive sample range and chart. Never cache current capacity or predictions.
    revision = (store.db.total_changes, store.db.execute("PRAGMA data_version").fetchone()[0])
    key = (end, last["total"], revision)
    cached = None if store.db.in_transaction else store.series.get(v)
    if cached and cached[0] == key:
        _, start, count, first, chart = cached
    else:
        # A resized volume starts a new series, even if a previous size returns.
        mismatch = store.rows(
            "SELECT at FROM samples WHERE volume=? AND at<=? AND (total!=? OR free<0 OR free>total) ORDER BY at DESC LIMIT 1",
            v,
            end,
            last["total"],
        )
        start = math.nextafter(mismatch[0]["at"], math.inf) if mismatch else 0
        count = store.rows(
            "SELECT count(*) AS n FROM samples WHERE volume=? AND at BETWEEN ? AND ?", v, start, end
        )[0]["n"]
        if not count:
            return empty()
        first = store.rows(following, v, start, end)[0]
        if count <= 240:
            chart = store.rows(select + " ORDER BY at,rowid", v, start, end)
        else:
            chart = [first]
            for i in range(1, 239):
                target = first["at"] + (end - first["at"]) * i / 239
                point = store.rows(following, v, target, end)[0]
                if point["at"] != chart[-1]["at"]:
                    chart.append(point)
            chart.append(last)
        if not store.db.in_transaction:
            if v not in store.series and len(store.series) >= 26:
                store.series.pop(next(iter(store.series)))
            store.series[v] = (key, start, count, first, chart)

    def nearest(at, tolerance):
        before = store.rows(prior, v, max(start, at - tolerance), at)
        after = store.rows(following, v, max(start, at), min(end, at + tolerance))
        return min(before + after, key=lambda row: abs(row["at"] - at), default=None)

    changes = {}
    for name, period in dict(hour=3600, day=DAY, week=7 * DAY, month=30 * DAY).items():
        point = nearest(now - period, period * 0.15)
        if point and end - point["at"] >= period * 0.8:
            changes[name] = point["free"] - last["free"]
    span = end - first["at"]
    daily = None
    if count >= 3 and span >= DAY:
        daily = round((first["free"] - last["free"]) * DAY / span, 2)

    anchors = [last]
    for day in range(1, 31):
        target = end - day * DAY
        if target + DAY / 4 < first["at"]:
            break
        point = nearest(target, DAY / 4)
        if point:
            if anchors[-1]["at"] - point["at"] > 2.5 * DAY:
                break
            anchors.append(point)
    forecast = predict(anchors[::-1], disk.free if disk else last["free"], threshold, now)
    recent = store.rows(select + " ORDER BY at DESC,rowid DESC LIMIT 31", v, start, end)[::-1]
    rates = [
        (a["free"] - b["free"]) / (b["at"] - a["at"])
        for a, b in zip(recent, recent[1:])
        if b["at"] - a["at"] >= 1
    ]
    sudden = False
    if len(rates) >= 6:
        base = rates[:-1]
        median = statistics.median(base)
        mad = statistics.median(abs(x - median) for x in base)
        sudden = rates[-1] > max(0, median + 6 * mad, 3 * median)

    return dict(
        points=list({p["at"]: p.copy() for p in chart}.values()),
        changes=changes,
        daily=daily,
        days=forecast.trigger_days,
        sudden=sudden,
        count=count,
        forecast=forecast.model_dump(),
    )
