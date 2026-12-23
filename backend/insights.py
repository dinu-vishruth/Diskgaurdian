"""Read-only queries over the bounded index. Association labels are hypotheses."""

from collections import Counter
from pathlib import Path

from .associations import association
from .config import Strict
from .database import decode
from .policy import classify
from .scanner import Item


class AppUsage(Strict):
    name: str
    size: int
    count: int
    categories: dict[str, int]
    sample_folder: str
    basis: str


class Candidate(Strict):
    identity: str
    path: str
    modified: str
    policy: str


class Group(Strict):
    size: int
    extension: str
    count: int
    files: list[Candidate]


class Insights(Strict):
    report: str
    indexed: int
    logical: int
    categories: dict[str, int]
    apps: list[AppUsage]
    app_count: int
    unattributed: int
    groups: list[Group]
    more_groups: bool


def require_report(store, volume, report):
    latest = store.reports(volume, 1)
    cycle = store.get("cycle:" + volume)
    if not latest or latest[0]["id"] != report or not cycle:
        raise ValueError("Index changed. Refresh the dashboard or run a new investigation.")
    return cycle


def insights(store, settings, disk, report) -> Insights:
    v = disk.volume
    with store.lock:
        cycle = require_report(store, v, report)
        rows = store.rows(
            """SELECT json_extract(data,'$.app') AS app,
                json_extract(data,'$.category') AS category,
                count(*) AS n, sum(size) AS bytes, min(path) AS sample
                FROM file_index WHERE volume=? AND cycle=? GROUP BY app,category""",
            v,
            cycle,
        )
        totals = Counter()
        cats = Counter()
        indexed = 0
        for row in rows:
            totals[row["app"]] += row["bytes"]
            cats[row["category"]] += row["bytes"]
            indexed += row["n"]
        unattributed = totals.pop("", 0)
        apps = []
        for app, size in totals.most_common(24):
            matches = [row for row in rows if row["app"] == app]
            sample = Path(max(matches, key=lambda row: row["bytes"])["sample"])
            apps.append(
                AppUsage(
                    name=app,
                    size=size,
                    count=sum(row["n"] for row in matches),
                    categories={row["category"]: row["bytes"] for row in matches},
                    sample_folder=str(sample.parent),
                    basis=association(sample)[1],
                )
            )
        # Group by metadata only. Do not read file contents or follow paths.
        keys = store.rows(
            """SELECT size,extension,count(*) AS n FROM file_index
                WHERE volume=? AND cycle=? AND size>0 AND extension<>''
                AND json_extract(data,'$.links')=1 GROUP BY size,extension HAVING count(*)>1
                ORDER BY size DESC,extension LIMIT 51""",
            v,
            cycle,
        )
        groups = []
        for key in keys[:50]:
            files = []
            for row in store.rows(
                """SELECT data FROM file_index WHERE volume=? AND cycle=?
                AND size=? AND extension=? AND json_extract(data,'$.links')=1 ORDER BY path,id LIMIT 12""",
                v,
                cycle,
                key["size"],
                key["extension"],
            ):
                x = Item(**decode(row["data"]))
                files.append(
                    Candidate(
                        identity=x.identity,
                        path=x.path,
                        modified=str(x.mtime_ns),
                        policy=classify(x, settings, disk.root)[0],
                    )
                )
            groups.append(
                Group(size=key["size"], extension=key["extension"], count=key["n"], files=files)
            )
        return Insights(
            report=report,
            indexed=indexed,
            logical=sum(cats.values()),
            categories=dict(cats),
            apps=apps,
            app_count=len(totals),
            unattributed=unattributed,
            groups=groups,
            more_groups=len(keys) > 50,
        )
