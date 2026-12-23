"""Drive-bound diagnostic conversations. No chat text is persisted or sent to a model."""

import re
import time
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .agent import Evidence, Investigation, intent_for
from .analysis import history, summarize
from .config import Key, Strict
from .database import encode, uid
from .folders import FileQuery, FolderIndex, FolderRef
from .insights import insights

Reference = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Title = Annotated[
    str, Field(min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\u202a-\u202e\u2066-\u2069]+$")
]


class Ask(Strict):
    drive: Key
    text: str | None = Field(None, min_length=1, max_length=1500)
    previous: Reference | None = None
    search: Reference | None = None
    folder: FolderRef | None = None

    @model_validator(mode="after")
    def validate_question(self):
        if self.search:
            if self.text is not None or self.previous or self.folder:
                raise ValueError("Run a saved search separately")
        elif not self.text or not self.text.strip():
            raise ValueError("Enter a question")
        return self


class Criteria(Strict):
    intent: Literal[
        "outcomes",
        "permissions",
        "protect",
        "explain",
        "duplicate",
        "relocation",
        "old",
        "development",
        "cache",
        "applications",
        "prevent",
        "growth",
        "forecast",
        "largest",
        "investigate",
    ]
    period: Literal["hour", "day", "week", "month"] | None = None
    limit: int = Field(default=5, ge=1, le=20)
    video: bool = False


class SaveSearch(Strict):
    drive: Key
    turn: Reference
    title: Title


class EditSearch(Strict):
    drive: Key
    id: Reference
    action: Literal["rename", "delete"]
    title: Title | None = None


class SavedSearch(Strict):
    id: Reference
    title: Title
    at: float
    criteria: Criteria


class Usage(Strict):
    rounds: int
    attempts: int
    tokens: int
    seconds: float
    reserved_usd: float
    issue: str | None


class NextStep(Strict):
    page: Literal["Storage explorer", "Settings", "History", "Recovery planner", "Overview", "Cleanup"]
    advice: str
    basis: str


class Answer(Strict):
    id: Reference
    source: str
    message: str
    evidence: list[Evidence]
    inference: Usage
    criteria: Criteria
    contextual: bool
    report: str | None
    savable: bool
    step: NextStep
    suggestions: list[str]
    folder: str | None = None


@dataclass(frozen=True)
class Turn:
    expires: float
    volume: str
    version: str
    report: str | None
    criteria: Criteria
    files: tuple[str, ...]
    scoped: bool
    application: str | None
    folder: FolderRef | None = None


FILE_EVIDENCE = {
    "get_largest_files",
    "get_file_metadata",
    "old_files",
    "generate_relocation_proposal",
    "detect_duplicate_candidates",
    "check_action_permissions",
}
RANKS = ("first", "second", "third", "fourth", "fifth")
PERIOD = re.compile(r"\b(hour|day|week|month)\b")
ORDINAL = re.compile(r"\b(first|second|third|fourth|fifth)\b")
REFERENCE = re.compile(r"\b(those|these|them|that file|this file|that one|this one|it)\b")
TOP = re.compile(r"\b(?:top|first|show|largest)\s+(\d{1,3})\b")


def interpret(text, prior):
    question = text.casefold()
    intent = intent_for(question)[0]
    if intent == "forecast":
        return Criteria(intent="forecast"), (), False
    period = PERIOD.search(question)
    count = TOP.search(question)
    ordinal = ORDINAL.search(question) if not count else None
    restrict = bool(
        ordinal
        or (
            prior
            and REFERENCE.search(question)
            and intent
            in {
                "investigate",
                "relocation",
                "permissions",
                "old",
                "largest",
                "protect",
                "explain",
                "cache",
            }
        )
    )
    video = bool(re.search(r"\b(videos?|recordings?)\b", question))
    refine = bool(re.search(r"\b(only|just|instead|same|what about|how about|again)\b", question))
    context = False
    if prior is None and re.search(
        r"\b(those|these|them|that file|that one|that app|its cache|its files)\b", question
    ):
        raise ValueError("Start with a current file list or application ranking.")
    if ordinal and not prior:
        raise ValueError("Ask for a file list first")
    if prior and (restrict or refine or (intent == "investigate" and (video or count))):
        context = True
        if intent == "investigate":
            intent = (
                prior.criteria.intent
                if not video or prior.criteria.intent in {"duplicate", "relocation", "old", "largest"}
                else "largest"
            )
        if period:
            intent = "growth"
            restrict = False
        if restrict and re.search(r"\b(free|recover|move|impact|relocate)\b", question):
            intent = "relocation"
        if restrict and re.search(r"\b(safe|delete|protect(ed)?|why|allowed|details)\b", question):
            intent = "permissions"
        if restrict and intent == "cache":
            intent = "permissions"
        if not video and "all files" not in question:
            video = prior.criteria.video
    if video and intent == "investigate":
        intent = "largest"
    previous = prior.criteria if context else None
    limit = max(1, min(20, int(count[1]))) if count else (previous.limit if previous else 5)
    window = (
        period[1] if period else (previous.period if previous and previous.intent == intent else None)
    )
    ids = ()
    if prior and (restrict or (context and prior.scoped and not period)):
        ids = prior.files
        if ordinal:
            n = RANKS.index(ordinal[1])
            ids = ids[n : n + 1]
        if not ids:
            raise ValueError("No matching file in the previous result. Ask for a file list first.")
    return Criteria(intent=intent, period=window, video=video, limit=limit), ids, context


def recommendation(criteria, evidence, report):
    intent = criteria.intent
    basis = evidence[0].name
    page = "Storage explorer"
    advice = "Inspect the indexed metadata and scan coverage before deciding what to keep."
    if intent in {"protect", "permissions"}:
        page = "Settings"
        advice = "Add any important paths to Protection. This answer grants no permission."
    elif intent == "outcomes":
        page = "History"
        advice = "Review individual receipts and observed changes in free space."
    elif intent == "explain":
        page = "History"
        advice = "Check earlier transfers and the recovery options for verified moves."
    elif intent == "forecast":
        page = "Overview"
        advice = "Check the forecast range and model a change in free space. Only recorded capacity checks inform the trend."
    elif not report:
        page = "Overview"
        advice = "Run a metadata investigation to collect evidence on this drive."
    elif intent == "duplicate":
        advice = (
            "Review candidates under Duplicates. Only an explicit local comparison can verify a pair."
        )
    elif intent == "relocation" and evidence[0].rows:
        page = "Recovery planner"
        advice = (
            "Compare eligible files with your recovery target. The planner starts a fresh selection."
        )
    elif intent == "applications":
        advice = "Open Apps to check the inferred owner, sample directory and category breakdown."
    elif intent in {"growth", "investigate", "prevent"}:
        page = "Overview"
        advice = "Compare the free-space chart with recent investigation coverage."
    elif intent in {"development", "cache"}:
        page = "Cleanup"
        advice = "Review the default pip wheel cache separately. Manage other caches in their owning applications."
    return NextStep(page=page, advice=advice, basis=basis)


class Conversation:
    """In-memory turns are short-lived, bounded and referenced by opaque answer IDs."""

    def __init__(self, g):
        self.g = g
        self.store = g.store
        self.turns: dict[str, Turn] = {}

    def clear(self):
        self.turns.clear()

    def expire(self):
        now = time.monotonic()
        self.turns = {k: v for k, v in self.turns.items() if v.expires > now}

    def previous(self, key, v, report):
        self.expire()
        turn = self.turns.get(key)
        if (
            not turn
            or turn.volume != v
            or turn.version != self.store.get("settings_version")
            or turn.report != report
        ):
            raise ValueError("Context expired or changed. Clear chat and ask a fresh question.")
        return turn

    def searches(self, drive):
        _, w, _ = self.g.watch(drive)
        return [
            SavedSearch(**(r | dict(criteria=Criteria.model_validate_json(r["criteria"]))))
            for r in self.store.rows(
                "SELECT id,title,at,criteria FROM searches WHERE volume=? ORDER BY at DESC", w.volume
            )
        ]

    def save(self, request: SaveSearch):
        _, w, _ = self.g.watch(request.drive)
        report = next(iter(self.store.reports(w.volume, 1)), {})
        turn = self.previous(request.turn, w.volume, report.get("id"))
        if turn.scoped or turn.folder:
            raise ValueError("Only general searches can be remembered")
        key = uid()
        title = request.title.strip()
        if not title:
            raise ValueError("Enter a label")
        with self.store.tx() as db:
            if db.execute("SELECT count(*) FROM searches").fetchone()[0] >= 100:
                raise ValueError("Saved search limit reached")
            db.execute(
                "INSERT INTO searches VALUES(?,?,?,?,?)",
                (key, time.time(), w.volume, title, encode(turn.criteria.model_dump())),
            )
            self.store.event("search_saved", key, intent=turn.criteria.intent, drive=w.drive)
        return {"id": key}

    def edit(self, request: EditSearch):
        _, w, _ = self.g.watch(request.drive)
        with self.store.tx() as db:
            if request.action == "delete":
                result = db.execute(
                    "DELETE FROM searches WHERE id=? AND volume=?", (request.id, w.volume)
                )
            else:
                title = (request.title or "").strip()
                if not title:
                    raise ValueError("Enter a label")
                result = db.execute(
                    "UPDATE searches SET title=?,at=? WHERE id=? AND volume=?",
                    (title, time.time(), request.id, w.volume),
                )
            if not result.rowcount:
                raise ValueError("Saved search unavailable")
            self.store.event("search_changed", request.id, action=request.action, drive=w.drive)
        return {"updated": True}

    def ask(self, request: Ask):
        s, w, d = self.g.watch(request.drive)
        v = w.volume
        report = next(iter(self.store.reports(v, 1)), {})
        key = report.get("id")
        application = None
        if request.search:
            saved = next((x for x in self.searches(request.drive) if x.id == request.search), None)
            if not saved:
                raise ValueError("Saved search unavailable")
            criteria = saved.criteria
            ids, context = (), False
        else:
            prior = self.previous(request.previous, v, key) if request.previous else None
            if prior and prior.folder != request.folder:
                raise ValueError("Folder selection changed. Start a new topic.")
            if (
                prior
                and prior.application
                and re.search(r"\b(its|that app|this app)\b", request.text, re.I)
            ):
                application = prior.application
                criteria = Criteria(
                    intent="cache" if "cache" in request.text.lower() else "largest",
                    limit=prior.criteria.limit,
                )
                ids, context = (), True
            else:
                criteria, ids, context = interpret(request.text, prior)
        index = None
        if (
            not request.folder
            and report
            and self.store.get("cycle:" + v)
            and criteria.intent
            in {"applications", "duplicate", "cache", "development", "investigate", "prevent", "growth"}
        ):
            index = insights(self.store, s, d, key)
            report.update(
                apps={a.name: a.size for a in index.apps},
                categories=index.categories,
                duplicate_candidates=[
                    (x.path, group.size) for group in index.groups for x in group.files
                ],
            )
        if request.folder:
            with self.store.lock:
                folder = FolderIndex(self.store, d, request.folder)
                view, apps = folder.view(report)
                query = FileQuery(
                    drive=d.drive,
                    folder=request.folder,
                    order="oldest" if criteria.intent == "old" else "largest",
                )
                items = folder.files(query, limit=250, video=criteria.video, ids=ids, app=application)
                if ids:
                    items.sort(key=lambda x: ids.index(x.identity))
                report = dict(
                    id=key,
                    scope=view.path,
                    app_filter=bool(application),
                    growth=dict(
                        folders={
                            path: amount
                            for path, amount in report.get("growth", {}).get("folders", {}).items()
                            if path == view.path or path.startswith(folder.prefix)
                        }
                    ),
                    count=view.count,
                    logical=view.size,
                    complete=report.get("complete", False),
                    categories=view.categories,
                    apps=apps,
                    folders={x.name: x.size for x in view.children},
                )
                if ids or application or criteria.video:
                    report.update(summarize(items))
                    report["folders"] = {}
                    report["growth"] = {}
        elif criteria.intent == "forecast":
            items = []
        elif ids:
            items = [self.store.item(v, k) for k in ids]
            report.pop("duplicate_candidates", None)
            report.update(summarize(items))
        elif application:
            items = self.store.items(v, app=application)
            if not items:
                raise ValueError("The application is no longer indexed. Ask for a fresh ranking.")
            report.update(summarize(items))
            if index:
                selected = next((x for x in index.apps if x.name == application), None)
                if selected:
                    report.update(categories=selected.categories, apps={selected.name: selected.size})
        else:
            items = self.store.items(v)
        agent = Investigation(
            self.store,
            s,
            w,
            d,
            {} if request.folder else history(self.store, v, w.limits(d.total)[0], disk=d),
            report,
            items,
        )
        result = agent.ask(request.text or "", criteria=criteria, scoped=bool(ids))
        evidence = result["evidence"]
        focus = next((x for x in evidence if x.name in FILE_EVIDENCE and x.rows), None)
        # Resolve references exclusively from actual displayed rows, never from chat text.
        mapping = {x.path: x.identity for x in agent.items}
        if (
            focus
            and focus.name == "detect_duplicate_candidates"
            and not ids
            and "duplicate_candidates" in report
        ):
            mapping = {x.path: x.identity for group in index.groups for x in group.files}
        visible = tuple(mapping[path] for path, _ in focus.rows if path in mapping) if focus else ()
        if criteria.intent == "applications":
            visible = ()
        if criteria.intent == "applications" and evidence[0].rows:
            application = evidence[0].rows[0][0]
        scoped = bool(ids or (application and context and criteria.intent != "applications"))
        self.expire()
        if len(self.turns) >= 64:
            self.turns.pop(next(iter(self.turns)))
        self.turns[result["id"]] = Turn(
            time.monotonic() + 1800,
            v,
            self.store.get("settings_version"),
            key,
            criteria,
            visible,
            scoped,
            application,
            request.folder,
        )
        if ids:
            result["message"] = (
                "Using the previously listed file. "
                if len(ids) == 1
                else f"Using {len(ids)} previously listed files. "
            ) + result["message"]
        if scoped and application:
            result["message"] = f"Using the inferred app “{application}”. " + result["message"]
        suggestions = (
            ["Show its largest files", "How big is its cache?"]
            if criteria.intent == "applications" and application
            else ["Can I move those?", "Is the first one protected?"]
            if visible
            else ["What about last month?", "Which app uses the most storage?"]
            if criteria.intent == "growth"
            else ["Show the largest files", "What grew this week?"]
        )
        step = recommendation(criteria, evidence, report)
        if request.folder:
            if not visible and not application:
                suggestions = ["Show the largest files", "Which app uses the most storage?"]
            if step.page != "Settings":
                step = NextStep(
                    page="Storage explorer",
                    basis=evidence[0].name,
                    advice="Review the indexed files and policy labels in this folder.",
                )
        self.store.event(
            "conversation_turn",
            result["id"],
            folder=bool(request.folder),
            contextual=context,
            scoped=scoped,
            saved_search=bool(request.search),
            intent=criteria.intent,
        )
        return Answer(
            **result,
            criteria=criteria,
            report=key,
            contextual=context,
            savable=not scoped and not request.folder,
            folder=report.get("scope"),
            step=step,
            suggestions=suggestions,
        )
