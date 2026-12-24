from __future__ import annotations

import os
import re
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Key = Annotated[str, Field(pattern=r"^[A-Z]$")]
ClockTime = Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]


class Watch(Strict):
    drive: Key
    volume: str = Field(min_length=1, max_length=100)
    unit: Literal["GB", "%"]
    trigger: float = Field(gt=0)
    target: float = Field(gt=0)
    warning_days: int | None = Field(None, ge=1, le=90, strict=True)
    destination: Key | None = None
    destination_volume: str | None = None

    def same_scope(self, other: Watch):
        # A notification preference cannot reset the low-space latch or change execution authority.
        return self.model_copy(update={"warning_days": other.warning_days}) == other

    def limits(self, total: int) -> tuple[int, int]:
        scale = Decimal(total) / 100 if self.unit == "%" else Decimal(10**9)
        low, high = (
            int((Decimal(str(n)) * scale).to_integral_value(rounding=ROUND_CEILING))
            for n in (self.trigger, self.target)
        )
        if not 0 < low < high <= total:
            raise ValueError(f"{self.drive}: choose a higher recovery target within capacity")
        return low, high

    @model_validator(mode="before")
    @classmethod
    def numeric_limits(cls, values):
        if isinstance(values, dict) and any(
            isinstance(values.get(k), bool) for k in ("trigger", "target")
        ):
            raise ValueError("Enter numeric thresholds")
        return values

    @model_validator(mode="after")
    def valid(self):
        if self.target <= self.trigger or self.unit == "%" and self.target > 100:
            raise ValueError("Recovery must exceed the trigger and fit the drive")
        if self.destination == self.drive or bool(self.destination) != bool(self.destination_volume):
            raise ValueError("Choose a different identified destination")
        return self


class Settings(Strict):
    drives: list[Watch] = Field(min_length=1, max_length=26)
    protected: list[Annotated[str, Field(min_length=3, max_length=1024)]] = Field(
        default_factory=list, max_length=500
    )
    interval: int = Field(15, ge=1, le=1440)
    cooldown: int = Field(360, ge=1, le=43200)
    notifications: bool = Field(True, strict=True)
    notify_minutes: int = Field(360, ge=1, le=43200)
    quiet_start: ClockTime | None = None
    quiet_end: ClockTime | None = None
    daily: ClockTime | None = None
    battery_saver: bool = Field(True, strict=True)
    monitoring: bool = Field(True, strict=True)
    startup: bool = Field(False, strict=True)
    tray: bool = Field(True, strict=True)
    auto_index_cleanup: bool = Field(False, strict=True)
    retention: int = Field(30, ge=1, le=365)
    scan_entries: int = Field(15000, ge=100, le=100000)
    scan_seconds: int = Field(30, ge=1, le=300)
    scan_rate: int = Field(3000, ge=50, le=20000)
    comparison_mib_s: int = Field(64, ge=1, le=512)
    comparison_seconds: int = Field(120, ge=1, le=1800)
    provider: Literal["offline", "ollama", "groq"] = "offline"
    model: str = Field("", max_length=100, pattern=r"^[a-zA-Z0-9._:/-]*$")
    cloud_consent: bool = Field(False, strict=True)
    monthly_usd: float = Field(0, ge=0, le=10000)
    usd_per_million: float = Field(0, ge=0, le=10000)
    iterations: int = Field(2, ge=1, le=5)
    tool_calls: int = Field(8, ge=2, le=20)
    inference_seconds: int = Field(15, ge=1, le=90)
    tool_seconds: int = Field(5, ge=1, le=60)
    tokens: int = Field(4096, ge=1024, le=16384)
    retries: int = Field(1, ge=0, le=3)
    temperature: float = Field(0.1, ge=0, le=1)

    @model_validator(mode="after")
    def validate_all(self):
        if len({x.drive for x in self.drives}) != len(self.drives):
            raise ValueError("Duplicate drive")
        if bool(self.quiet_start) != bool(self.quiet_end):
            raise ValueError("Choose both quiet hours")
        if self.provider != "offline" and not self.model:
            raise ValueError("Select a model")
        if self.provider == "groq" and not (
            self.cloud_consent and self.monthly_usd and self.usd_per_million
        ):
            raise ValueError("Groq needs explicit consent, a budget and a rate ceiling")
        for p in self.protected:
            if not re.match(r"^[a-zA-Z]:\\", p) or unsafe(p[3:]):
                raise ValueError("Protected paths must be absolute local Windows paths")
        return self


def unsafe(relative: str) -> bool:
    return any(
        part in (".", "..")
        or part.endswith((" ", "."))
        or re.search(r'[:/*?"<>|\x00-\x1f\u202a-\u202e\u2066-\u2069]', part)
        or (
            os.name == "nt"
            and (
                os.path.isreserved(part) if hasattr(os.path, "isreserved") else Path(part).is_reserved()
            )
        )
        for part in relative.split("\\")
    )
