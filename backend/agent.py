import re
import time
from pathlib import Path
from typing import Literal

from pydantic import Field

from .config import Strict
from .database import uid
from .forecast import describe, duration
from .policy import classify
from .providers import LLMProvider, Selection, failure
from .scanner import VIDEO

TOOLS = {
    "get_disk_usage": "Current free and total bytes",
    "list_monitored_drives": "Configured drive letters",
    "scan_directory": "Coverage of the latest bounded pass",
    "get_largest_files": "Largest indexed files",
    "get_largest_directories": "Largest observed direct folder totals",
    "analyze_storage_growth": "Net and folder changes",
    "get_storage_forecast": "Local estimate of time to the trigger and a full drive",
    "identify_cache_usage": "Observed cache categories",
    "inspect_development_storage": "Build and package artifacts",
    "detect_duplicate_candidates": "Same-size and extension candidates",
    "get_file_metadata": "Metadata of the largest files",
    "get_storage_history": "Recent measured changes",
    "get_user_preferences": "Watermarks and policy",
    "estimate_recoverable_space": "Reviewable logical bytes",
    "generate_cleanup_proposal": "Report existing cleanup permissions",
    "generate_relocation_proposal": "Reviewable personal files",
    "estimate_action_impact": "Possible source bytes if moved",
    "check_action_permissions": "Deterministic file classifications",
    "request_user_approval": "Explain the explicit approval route",
    "application_usage": "Inferred application totals",
    "old_files": "Largest indexed files ordered by age",
    "review_history": "Retained transfer outcomes and logical bytes",
}
RULES = [
    (
        "outcomes",
        r"previous (cleanup|move|transfer)|recover(ed|y history)|rejected|skipped|cleanup history|transfer history",
        ["review_history", "get_disk_usage"],
    ),
    (
        "permissions",
        r"can i (delete|remove)|delete|erase|allowed|permissions?|is (this|it|that) safe",
        ["check_action_permissions", "generate_cleanup_proposal"],
    ),
    ("protect", "protect|exclude|programming", ["get_user_preferences", "check_action_permissions"]),
    ("explain", "approv|consequence", ["request_user_approval", "estimate_action_impact"]),
    ("duplicate", "duplicat|identical", ["detect_duplicate_candidates"]),
    (
        "relocation",
        r"\bmove\b|relocat|transfer|recovery target|free up|recovery plan",
        ["generate_relocation_proposal", "estimate_action_impact"],
    ),
    (
        "forecast",
        r"forecast|predict|run out|fill up|(?:get|be|become) full|time (?:left|remaining)|how (?:long|many days).*(?:space|storage|drive|disk|until|before)|(?:reach|hit|cross) (?:my |the )?(?:trigger|threshold)",
        ["get_storage_forecast", "get_disk_usage"],
    ),
    ("old", r"\bold\b|unmodified|modified", ["old_files"]),
    (
        "development",
        "develop|project|node|python|build",
        ["inspect_development_storage", "identify_cache_usage"],
    ),
    ("cache", "cache|clean|safe|junk", ["identify_cache_usage", "generate_cleanup_proposal"]),
    ("applications", "application|app\\b|software", ["application_usage"]),
    ("prevent", "prevent|recurr|again", ["analyze_storage_growth", "identify_cache_usage"]),
    (
        "growth",
        "week|month|today|yesterday|hour|grow|grew|when|forecast|run out",
        ["get_storage_history", "analyze_storage_growth", "get_largest_directories"],
    ),
    ("largest", "largest|biggest|large", ["get_largest_files", "get_largest_directories"]),
    (
        "investigate",
        ".*",
        [
            "get_disk_usage",
            "analyze_storage_growth",
            "get_largest_directories",
            "application_usage",
            "generate_relocation_proposal",
        ],
    ),
]


# Folder questions are answered locally. Drive history and actions have no folder scope.
FOLDER_TOOLS = {
    "growth": ["analyze_storage_growth"],
    "investigate": ["get_largest_directories", "get_largest_files"],
    "largest": ["get_largest_files", "get_largest_directories"],
    "old": ["old_files"],
    "permissions": ["check_action_permissions"],
    "protect": ["check_action_permissions"],
    "relocation": ["generate_relocation_proposal"],
    "applications": ["application_usage"],
    "development": ["inspect_development_storage", "identify_cache_usage"],
    "cache": ["identify_cache_usage"],
    "explain": ["request_user_approval"],
}


class Evidence(Strict):
    name: str
    status: Literal["observed", "estimate", "recommendation", "hypothesis", "unavailable"]
    rows: list[tuple[str, int | float | str]] = Field(max_length=32)
    origin: Literal["required", "adaptive", "model"] = "required"
    seconds: float = 0
    error: str | None = None


def intent_for(text):
    return next((k, tools) for k, rx, tools in RULES if re.search(rx, text, re.IGNORECASE | re.DOTALL))


class Investigation:
    def __init__(self, store, s, w, d, history, report, items, trace=None):
        self.store = store
        self.s = s
        self.w = w
        self.d = d
        self.h = history
        self.r = report
        self.items = items
        self.trace = trace or uid()
        self.results = {}
        rejected = store.suppressed(w.volume)
        self.eligible = [
            x for x in items if x.identity not in rejected and classify(x, s, d.root)[0] == "B"
        ]
        self.video = False
        self.period = None

    def diagnostic(self, n, limit):
        r = self.r
        h = self.h
        cats = r.get("categories", {})
        files = self.items[:limit]
        if n == "review_history":
            rows = self.store.rows(
                """SELECT status, count(*) AS n, sum(coalesce(json_extract(data,'$.verified_logical'),0)) AS recovered
                FROM proposals WHERE volume=? GROUP BY status ORDER BY n DESC""",
                self.w.volume,
            )
            facts = {r["status"].capitalize() + " reviews": str(r["n"]) for r in rows}
            if rows:
                facts = {
                    "Verified logical bytes released": sum(
                        r["recovered"] for r in rows if r["status"] == "verified"
                    ),
                    **facts,
                }
            cleanup = self.store.rows(
                """SELECT count(*) AS n,sum(json_extract(data,'$.verified_logical')) AS total
                FROM cache_receipts WHERE volume=? AND status='verified'""",
                self.w.volume,
            )[0]
            if cleanup["n"]:
                facts = {
                    "Verified pip cache removal": cleanup["total"],
                    "Verified pip cleanups": str(cleanup["n"]),
                    **facts,
                }
            return "observed", facts
        if n == "get_disk_usage":
            return "observed", {"Free": self.d.free, "Total": self.d.total}
        if n == "list_monitored_drives":
            return "observed", {w.drive + ":": w.unit for w in self.s.drives}
        if n == "get_user_preferences":
            return "observed", {
                "Trigger": str(self.w.trigger) + self.w.unit,
                "Target": str(self.w.target) + self.w.unit,
                "Index cleanup": "Enabled" if self.s.auto_index_cleanup else "Off",
            }
        if n == "scan_directory":
            return "observed", {
                "Logical bytes": r["logical"],
                "Pass": "Complete" if r["complete"] else "Partial",
            } if r else {}
        if n == "get_storage_history":
            changes = h.get("changes", {})
            if self.period:
                changes = {self.period: changes[self.period]} if self.period in changes else {}
            return "observed", changes
        if n == "get_storage_forecast":
            f = h.get("forecast")
            if not f:
                return "unavailable", {}
            facts = {"Trigger": f["trigger"], "Daily readings": str(f["anchors"])}
            if f["status"] == "projected":
                return "estimate", {
                    "Time to trigger": duration(f["trigger_days"]),
                    "Time to full": duration(f["full_days"]),
                    "Estimated daily use": f["daily"],
                    **facts,
                }
            return "observed", {"Forecast status": f["detail"], **facts}
        if n == "analyze_storage_growth":
            return "estimate", (
                {"Net per day": h["daily"]} if h.get("daily") is not None else {}
            ) | r.get("growth", {}).get("folders", {})
        if n == "get_largest_directories":
            return "estimate", r.get("folders", {})
        if n == "application_usage":
            return "hypothesis", r.get("apps", {})
        if n == "identify_cache_usage":
            return "estimate", {k: v for k, v in cats.items() if "cache" in k.lower()}
        if n == "inspect_development_storage":
            return "estimate", {
                k: v
                for k, v in cats.items()
                if k
                in (
                    "Docker storage",
                    "Node dependencies",
                    "Build artifacts",
                    "Python environments",
                    "Python package cache",
                )
            }
        if n == "detect_duplicate_candidates":
            if "duplicate_candidates" in r:
                return "hypothesis", {
                    path: size
                    for path, size in r["duplicate_candidates"]
                    if not self.video or Path(path).suffix.lower() in VIDEO
                }
            ids = {x for group in r.get("duplicates", []) for x in group}
            return "hypothesis", {
                x.path: x.size
                for x in self.items
                if x.identity in ids and (not self.video or Path(x.path).suffix.lower() in VIDEO)
            }
        if n in {"get_largest_files", "get_file_metadata"}:
            return "observed", {
                x.path: (
                    x.size
                    if n == "get_largest_files"
                    else f"{x.size} bytes · {x.category} · {x.links} link(s)"
                )
                for x in files
            }
        if n == "old_files":
            return "observed", {
                x.path: time.strftime("%Y-%m-%d", time.localtime(x.mtime_ns / 1e9))
                for x in sorted(self.items, key=lambda x: x.mtime_ns)[:limit]
            }
        if n == "check_action_permissions":
            return "observed", {
                x.path: classify(x, self.s, self.d.root)[0]
                for x in getattr(self, "permission_items", files)
            }
        if n == "generate_relocation_proposal":
            return "recommendation", {x.path: x.size for x in self.eligible[:limit]}
        if n in {"estimate_recoverable_space", "estimate_action_impact"}:
            return "estimate", {
                "If moved after review": sum(x.size for x in self.eligible[:limit]),
                "If copied": 0,
                "Gap to your recovery target": max(0, self.w.limits(self.d.total)[1] - self.d.free),
            }
        if n == "generate_cleanup_proposal":
            count = self.store.rows(
                "SELECT count(*) AS n FROM cache_rules WHERE volume=? AND active=1", self.w.volume
            )[0]["n"]
            return "recommendation", {
                "DiskGuardian index": "Enabled" if self.s.auto_index_cleanup else "Off",
                "Active pip rules on this volume": str(count),
                "Scheduled checks": "Enabled" if self.s.monitoring else "Paused",
                "Review": "Open Cleanup to inspect the local pip cache. Chat cannot run maintenance.",
            }
        if n == "request_user_approval":
            return "recommendation", {
                "Review": "Choose a file in Explorer and review the exact operation in Approvals."
            }
        raise ValueError("Denied tool")

    def run(self, call: Selection, origin="required"):
        n = call.name
        if n in self.results or len(self.results) >= self.s.tool_calls:
            return
        if n not in TOOLS:
            self.store.event("denied_tool", self.trace)
            raise ValueError("Denied tool")
        start = time.monotonic()
        try:
            status, rows = self.diagnostic(n, call.limit)
            if time.monotonic() - start > self.s.tool_seconds:
                raise TimeoutError
            result = Evidence(
                name=n, status=status if rows else "unavailable", rows=list(rows.items())[: call.limit]
            )
        except (ValueError, OverflowError, OSError, TimeoutError) as exc:
            result = Evidence(name=n, status="unavailable", rows=[], error=type(exc).__name__)
        result.origin = origin
        result.seconds = time.monotonic() - start
        self.results[n] = result
        self.store.event(
            "tool",
            self.trace,
            name=n,
            origin=origin,
            status=result.status,
            seconds=result.seconds,
            error=result.error,
        )

    def ask(self, text, provider=None, use_model=True, *, criteria=None, scoped=False):
        intent, required = intent_for(text)
        limit = 5
        if criteria is not None:
            self.period = criteria.period
            intent = criteria.intent
            required = next(names for key, _, names in RULES if key == intent)
            limit = criteria.limit
        named = re.search(r"\b([a-z])\s*(?::|drive\b)", text, re.IGNORECASE)
        if named and named.group(1).upper() != self.d.drive:
            raise ValueError("Select the requested drive before asking about it")
        self.video = criteria.video if criteria else "video" in text.lower()
        if self.video:
            self.items = [x for x in self.items if Path(x.path).suffix.lower() in VIDEO]
            self.eligible = [x for x in self.eligible if Path(x.path).suffix.lower() in VIDEO]
        folder = self.r.get("scope")
        if folder:
            use_model = False
            if intent not in FOLDER_TOOLS:
                raise ValueError("This question needs drive-wide evidence. Exit folder mode to ask it.")
            required = FOLDER_TOOLS[intent]
            if intent == "largest" and re.search(r"\b(folders?|directories)\b", text, re.I):
                required = ["get_largest_directories"]
            elif intent == "largest" and (self.video or scoped or self.r.get("app_filter")):
                required = ["get_largest_files"]
        for n in required:
            self.run(Selection(name=n, limit=limit))
        if criteria:
            # Branch only on evidence already obtained. The model cannot grant authority.
            extra = []
            if (
                intent in {"largest", "old", "relocation", "duplicate"}
                and self.items
                and self.results[required[0]].rows
            ):
                extra = ["check_action_permissions"]
            if not folder and intent in {"growth", "investigate", "prevent"}:
                extra = ["get_disk_usage"]
                if self.h.get("sudden") or self.r.get("recurring"):
                    extra.append("identify_cache_usage")
                if self.d.free < self.w.limits(self.d.total)[1]:
                    extra.extend(["generate_relocation_proposal", "estimate_action_impact"])
            if intent == "cache" and self.results["identify_cache_usage"].rows:
                extra = ["application_usage"]
            if intent == "applications" and self.results["application_usage"].rows:
                extra = ["identify_cache_usage"]
            if scoped:
                extra = ["get_file_metadata", *extra]
            for n in extra:
                if n == "check_action_permissions":
                    # Label only the files the user was shown, preserving rank order.
                    by_path = {x.path: x for x in self.items}
                    shown = [by_path[p] for p, _ in self.results[required[0]].rows if p in by_path]
                    if not shown:
                        continue
                    self.permission_items = shown
                self.run(Selection(name=n, limit=limit), "adaptive")
        reason = None
        rounds = 0
        source = "offline"
        if intent != "forecast" and use_model and self.s.provider != "offline":
            provider = provider or LLMProvider(self.s, self.store, self.trace)
            try:
                for _ in range(self.s.iterations):
                    if len(self.results) >= self.s.tool_calls:
                        break
                    observation = {
                        n: {
                            "count": len(x.rows),
                            "bytes": [v for k, v in x.rows if isinstance(v, int)][:3],
                        }
                        for n, x in self.results.items()
                    }
                    rounds += 1
                    plan = provider.request_tool_calls(intent, list(TOOLS), observation)
                    if any(call.name not in TOOLS for call in plan.calls):
                        raise ValueError("Denied tool")
                    source = self.s.provider
                    before = len(self.results)
                    for call in plan.calls:
                        self.run(Selection(name=call.name, limit=min(limit, call.limit)), "model")
                    if before == len(self.results):
                        break
            except Exception as exc:
                reason = failure(exc)
                self.store.event("provider_unavailable", self.trace, error=reason)
                source = "offline fallback"
        message = {
            "permissions": "Policy labels below describe these indexed files. Chat cannot approve, delete or change them.",
            "outcomes": "These are retained transfer reviews and verified pip cleanups on this volume. Verified logical bytes can differ from the change in free space."
            if intent == "outcomes" and self.results["review_history"].rows
            else "There are no retained reviews or verified pip cleanups on this drive.",
            "protect": "Add the full folder path in Settings → Protection. Chat cannot change permissions.",
            "explain": "Copy keeps the original. Move authorizes removal only after a verified copy. Existing references may break. No action has run.",
            "duplicate": "Matching size and extension are clues only. Choose two files under Storage explorer → Duplicates to compare their contents locally.",
            "relocation": "Use Recovery planner to check these candidates against your target and destination. Copying retains the original.",
            "old": "These are the oldest modification dates among the largest indexed files. Age does not imply disposability.",
            "applications": "These are inferred from folder names. They may include shared data.",
            "prevent": "Check repeat growth below. Set a daily investigation and review the responsible app’s cache or recording settings.",
            "forecast": describe(self.h.get("forecast")),
            "growth": "Positive changes mean more storage used. A missing period lacks comparable samples.",
            "development": "Package and build data may be required. Review with the owning package manager.",
            "cache": "Cache estimates describe usage only. No personal files are authorized for cleanup.",
            "largest": "These are logical sizes from the available index.",
            "investigate": "Here is the available evidence. Folder totals cover directly observed files. A large folder alone does not establish the cause.",
        }[intent]
        if folder:
            message = {
                "growth": "These are increases in direct files between comparable folder scans. The latest report retains up to 24 increases across the drive. No fixed time window is implied.",
                "old": "Files are ordered by oldest modification date. Age does not imply disposability.",
                "investigate": "Each child folder total includes its descendants.",
                "relocation": "These are review candidates only. Copying retains the original.",
            }.get(intent, message)
            if required == ["get_largest_directories"]:
                message = "Each child folder total includes its descendants."
            if intent == "growth" and not self.results[required[0]].rows:
                message += " No comparable increase is available here."
        # User-visible conclusions are computed from validated, locally observed evidence.
        if intent in ("growth", "prevent", "investigate"):
            period = (
                criteria.period
                if criteria
                else next((p for p in ["hour", "week", "month", "day"] if p in text.lower()), None)
            )
            if period and not folder:
                change = self.h.get("changes", {}).get(period)
                if change is None:
                    message += f" I don’t have comparable samples for the last {period}."
                else:
                    message += (
                        f" Net space used changed by {change / 1e9:+.3f} GB over about one {period}."
                    )
            if self.h.get("sudden"):
                message += " The latest usage increase is unusually fast for this drive."
            if self.r.get("recurring"):
                message += " Repeated growth was observed in " + ", ".join(self.r["recurring"]) + "."
        if intent in ("growth", "investigate", "applications", "relocation", "largest", "development"):
            focus = {
                "growth": "analyze_storage_growth",
                "applications": "application_usage",
                "relocation": "generate_relocation_proposal",
                "largest": "get_largest_files",
                "development": "inspect_development_storage",
            }.get(intent, "get_largest_directories")
            if folder and required == ["get_largest_directories"]:
                focus = required[0]
            evidence = self.results.get(focus)
            if evidence and evidence.rows:
                candidates = [
                    (k, n) for k, n in evidence.rows if k != "Net per day" and isinstance(n, int)
                ]
                if candidates:
                    key, size = max(candidates, key=lambda p: p[1])
                    message += f" Largest {evidence.status} in this result is “{key}” ({size:,} bytes)."
                    if focus == "analyze_storage_growth":
                        message += " Folder changes use their previous comparable scan, which may cover a different period."
        if (
            intent == "permissions"
            and len(self.items) == 1
            and self.results["check_action_permissions"].rows
        ):
            code, reason_text = classify(self.items[0], self.s, self.d.root)
            message = f"{code} · {reason_text}. Chat cannot authorize a change.".replace(".. ", ". ")
        if intent == "cache" and self.results["identify_cache_usage"].rows:
            amount = sum(n for _, n in self.results["identify_cache_usage"].rows)
            message = f"The displayed cache categories total {amount:,} logical bytes. " + message
        if intent == "relocation" and not self.results["generate_relocation_proposal"].rows:
            message = "No eligible moves were found in this selection. Existing protection and past review decisions still apply."
        if (
            intent in {"largest", "old", "duplicate", "applications", "cache", "development"}
            and not self.results[required[0]].rows
        ):
            message += " No matching evidence is available in the current sample."
        if intent != "forecast" and self.r and not self.r.get("complete"):
            message += " Scan coverage is partial."
        if intent != "forecast" and not self.r:
            message += " Run an investigation to collect file metadata."
        if intent in ("investigate", "growth", "prevent") and self.h.get("forecast"):
            message += " " + describe(self.h["forecast"])
        if folder:
            message = (
                f"Folder index including descendants: {self.r['count']:,} files, "
                f"{self.r['logical']:,} logical bytes. " + message
            )
            if intent == "relocation" or self.video or scoped or self.r.get("app_filter"):
                message += " File diagnostics use up to 250 matching index entries."
        self.store.event(
            "answer",
            self.trace,
            intent=intent,
            source=source,
            investigation=self.r.get("id"),
            drive=self.d.drive,
        )
        return dict(
            id=self.trace,
            source=source,
            message=message,
            evidence=list(self.results.values()),
            inference=dict(
                rounds=rounds,
                attempts=getattr(provider, "attempts", 0),
                tokens=getattr(provider, "used", 0),
                reserved_usd=getattr(provider, "reserved_usd", 0),
                seconds=round(getattr(provider, "seconds", 0), 3),
                issue=reason,
            ),
        )
