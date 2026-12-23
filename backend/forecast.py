"""Local, read-only capacity estimates. Times are elapsed UTC days, amounts are bytes."""

from __future__ import annotations

from itertools import combinations
from statistics import median, quantiles
from typing import Literal

from .config import Strict

DAY = 86400
HORIZON = 90


class Forecast(Strict):
    status: Literal["collecting", "stale", "variable", "steady", "projected"]
    detail: str
    latest: float | None
    anchors: int
    span_days: float
    free: int
    trigger: int
    horizon_days: int = HORIZON
    daily: float | None = None
    recent_daily: float | None = None
    slow_daily: float | None = None
    fast_daily: float | None = None
    trigger_days: float | None = None
    full_days: float | None = None
    checks: int = 0
    median_error: float | None = None
    consistent: bool = False


def rates(points):
    """Each pair contributes one slope, regardless of the sampling frequency that day."""
    return [
        (a["free"] - b["free"]) * DAY / (b["at"] - a["at"])
        for a, b in combinations(points, 2)
        if b["at"] - a["at"] >= DAY / 2
    ]


def backtest(points):
    # Use only observations preceding each held-out reading. Compare at the actual elapsed time.
    errors = []
    for i in range(max(4, len(points) - 7), len(points)):
        previous, actual = points[i - 1], points[i]
        span = (actual["at"] - previous["at"]) / DAY
        if 0.75 <= span <= 1.25:
            prediction = previous["free"] - median(rates(points[:i])) * span
            errors.append(abs(prediction - actual["free"]))
    return errors


def crossing(amount, daily):
    if amount <= 0:
        return 0
    if daily and daily > 0 and amount <= HORIZON * daily:
        return amount / daily
    return None


def predict(points, free, trigger, now):
    """Points are oldest first, at most one per daily target, with gaps filtered upstream."""
    latest = points[-1]["at"] if points else None
    span = (latest - points[0]["at"]) / DAY if points else 0
    result = Forecast(
        status="collecting",
        detail="Collect at least four daily readings over roughly three days.",
        latest=latest,
        anchors=len(points),
        span_days=round(span, 2),
        free=free,
        trigger=trigger,
        trigger_days=crossing(free - trigger, None),
        full_days=crossing(free, None),
    )
    if latest is not None and now - latest > 1.5 * DAY:
        result.status = "stale"
        result.detail = (
            "The last recorded check is over 36 hours old. Resume monitoring for a fresh reading."
        )
        return result
    if len(points) < 4 or span < 2.75:
        return result

    low, daily, high = quantiles(rates(points), n=4, method="inclusive")
    recent = median(rates(points[-4:]))
    result.slow_daily, result.daily, result.fast_daily = low, daily, high
    result.recent_daily = recent
    errors = backtest(points)
    result.checks = len(errors)
    result.median_error = median(errors) if errors else None

    if high <= 0 and all(a["free"] <= b["free"] for a, b in zip(points[-4:], points[-3:])):
        result.status = "steady"
        result.detail = (
            "Free space has been steady or increasing. There is no sustained loss to project."
        )
    elif low <= 0 or recent <= 0 or points[0]["free"] <= points[-1]["free"]:
        result.status = "variable"
        result.detail = (
            "Recent and longer-term readings do not show a consistent loss. No date projected."
        )
    else:
        result.status = "projected"
        result.trigger_days = crossing(free - trigger, daily)
        result.full_days = crossing(free, daily)
        result.consistent = (
            len(points) >= 7
            and span >= 5.75
            and high <= 2 * low
            and daily / 2 <= recent <= 2 * daily
            and len(errors) >= 3
            and result.median_error <= daily
            and errors[-1] <= 2 * daily
        )
        if result.consistent:
            result.detail = "Recent and longer-term rates agree. Future downloads or cleanup can change the estimate."
        elif len(points) < 7 or len(errors) < 3:
            result.detail = "Preliminary estimate. More daily readings are needed for early warnings."
        elif recent > 2 * daily:
            result.detail = "Consumption accelerated over the last four readings. Your drive may fill sooner than projected."
        elif recent < daily / 2:
            result.detail = (
                "Consumption slowed over the last four readings. The projection may be early."
            )
        else:
            result.detail = "Rates vary. Treat the timing as tentative."
    return result


def duration(days):
    if days is None:
        return f"beyond {HORIZON} days"
    if days == 0:
        return "already reached"
    if days < 1:
        return "under one day"
    return "about one day" if round(days, 1) == 1 else f"about {days:.1f} days"


def describe(f):
    if not f:
        return "No forecast is available."
    if f["free"] == 0:
        return "The drive currently has no free space."
    reached = f["free"] <= f["trigger"]
    observation = "Free space is at or below your trigger. " if reached else ""
    if f["status"] != "projected":
        return observation + f["detail"]
    trigger = (
        "" if reached else "Estimated time to your trigger is " + duration(f["trigger_days"]) + ". "
    )
    full = "Estimated time to a full drive is " + duration(f["full_days"]) + ". "
    return observation + trigger + full + f["detail"]
