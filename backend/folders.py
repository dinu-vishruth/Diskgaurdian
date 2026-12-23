"""Read-only folder navigation over a single generation of the metadata index."""

import os
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from .config import Key, Strict
from .database import decode
from .insights import require_report
from .planner import Identity
from .policy import classify
from .scanner import VIDEO, Item

PAGE = 50
ORDERS = {
    "largest": "size DESC",
    "oldest": "json_extract(data,'$.mtime_ns') ASC",
    "newest": "json_extract(data,'$.mtime_ns') DESC",
}


class FolderRef(Strict):
    report: str = Field(pattern="^[a-f0-9]{32}$")
    anchor: Identity | None = None
    depth: int = Field(default=0, strict=True, ge=0, le=64)

    @model_validator(mode="after")
    def valid_anchor(self):
        if bool(self.depth) != bool(self.anchor):
            raise ValueError("Only the drive root can omit the file anchor")
        return self


class FolderRequest(Strict):
    drive: Key
    folder: FolderRef
    offset: int = Field(default=0, strict=True, ge=0, le=50000)


class FileQuery(FolderRequest):
    direct: bool = Field(False, strict=True)
    order: Literal["largest", "oldest", "newest"] = "largest"
    q: str = Field("", max_length=512)
    category: str = Field("", max_length=80)


class Crumb(Strict):
    name: str
    ref: FolderRef


class Child(Crumb):
    size: int
    count: int
    growth: int | None = None
    since: float | None = None


class FolderView(Strict):
    path: str
    crumbs: list[Crumb]
    size: int
    count: int
    direct_size: int
    direct_count: int
    folder_count: int
    children: list[Child]
    categories: dict[str, int]


class FileRow(Strict):
    path: str
    size: int
    mtime_ns: str
    created_ns: str
    identity: Identity
    links: int
    category: str
    app: str
    owner: str
    attrs: int
    policy: tuple[str, str]


class FilePage(Strict):
    files: list[FileRow]
    more: bool


class FolderIndex:
    """Use under store.lock so report validation and the reads see one snapshot."""

    def __init__(self, store, disk, ref: FolderRef):
        self.store = store
        self.ref = ref
        cycle = require_report(store, disk.volume, ref.report)
        parts = ()
        if ref.anchor:
            item = store.item(disk.volume, ref.anchor)
            parent = Path(item.path).parent
            if not parent.is_relative_to(disk.root):
                raise ValueError("Folder unavailable")
            parts = parent.relative_to(disk.root).parts[: ref.depth]
            if len(parts) != ref.depth or ".." in parts:
                raise ValueError("Folder unavailable")
        self.path = disk.root.joinpath(*parts)
        self.parts = parts
        self.drive = disk.drive
        self.prefix = str(self.path).rstrip(os.sep) + os.sep
        self.args = (disk.volume, cycle, self.prefix)

    def totals(self):
        categories, apps = Counter(), Counter()
        for app, category, size in self.store.db.execute(
            """SELECT json_extract(data,'$.app'),json_extract(data,'$.category'),sum(size)
               FROM file_index WHERE volume=? AND cycle=? AND instr(path,?)=1 GROUP BY 1,2""",
            self.args,
        ):
            categories[category] += size
            if app:
                apps[app] += size
        return dict(categories.most_common()), dict(apps.most_common(24))

    def view(self, report, offset=0):
        ref = self.ref
        crumbs = [Crumb(name=self.drive + ":", ref=FolderRef(report=ref.report))]
        for depth, name in enumerate(self.parts, 1):
            crumbs.append(Crumb(name=name, ref=ref.model_copy(update={"depth": depth})))
        children = []
        count = size = direct_count = direct_size = folders = 0
        # The empty group accounts for direct files. Each identity contributes once.
        rows = self.store.db.execute(
            """WITH scoped AS (
                 SELECT substr(path,length(?)+1) AS tail,id,size FROM file_index
                 WHERE volume=? AND cycle=? AND instr(path,?)=1
               )
               SELECT CASE WHEN instr(tail,?)>0 THEN substr(tail,1,instr(tail,?)-1)
                           ELSE '' END AS name,min(id),count(*),sum(size) AS bytes
               FROM scoped GROUP BY name ORDER BY bytes DESC,name""",
            (self.prefix, *self.args, os.sep, os.sep),
        )
        for name, anchor, n, amount in rows:
            count += n
            size += amount
            if not name:
                direct_count, direct_size = n, amount
                continue
            folders += 1
            if offset < folders <= offset + PAGE:
                path = str(self.path / name)
                children.append(
                    Child(
                        name=name,
                        count=n,
                        size=amount,
                        ref=FolderRef(report=ref.report, anchor=anchor, depth=ref.depth + 1),
                        growth=report.get("growth", {}).get("folders", {}).get(path),
                        since=report.get("baseline", {}).get(path),
                    )
                )
        categories, apps = self.totals()
        return FolderView(
            path=str(self.path),
            crumbs=crumbs,
            children=children,
            folder_count=folders,
            count=count,
            size=size,
            direct_count=direct_count,
            direct_size=direct_size,
            categories=categories,
        ), apps

    def files(self, query: FileQuery, *, limit=PAGE + 1, video=False, ids=(), app=None):
        # A literal separator-terminated prefix excludes similarly named siblings.
        sql = "SELECT data FROM file_index WHERE volume=? AND cycle=? AND instr(path,?)=1"
        args = list(self.args)
        if query.direct:
            sql += " AND parent=?"
            args.append(str(self.path))
        if query.q:
            sql += " AND instr(lower(path),lower(?))>0"
            args.append(query.q)
        if query.category:
            sql += " AND json_extract(data,'$.category')=?"
            args.append(query.category)
        if video:
            sql += " AND extension IN (" + ",".join("?" for _ in VIDEO) + ")"
            args.extend(VIDEO)
        if ids:
            sql += " AND id IN (" + ",".join("?" for _ in ids) + ")"
            args.extend(ids)
        if app:
            sql += " AND json_extract(data,'$.app')=?"
            args.append(app)
        sql += " ORDER BY " + ORDERS[query.order] + ",path,id LIMIT ? OFFSET ?"
        return [Item(**decode(row["data"])) for row in self.store.rows(sql, *args, limit, query.offset)]


def browse(g, request: FolderRequest):
    settings, _, disk = g.watch(request.drive)
    with g.store.lock:
        index = FolderIndex(g.store, disk, request.folder)
        if isinstance(request, FileQuery):
            rows = index.files(request)
            return FilePage(
                files=[
                    FileRow(**x.json(), policy=classify(x, settings, disk.root)) for x in rows[:PAGE]
                ],
                more=len(rows) > PAGE,
            )
        report = g.store.reports(disk.volume, 1)[0]
        return index.view(report, request.offset)[0]
