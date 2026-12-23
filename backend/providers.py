"""Only a fixed, aggregate vocabulary crosses the model boundary."""

from __future__ import annotations

import ctypes as c
import json
import re
import time
from ctypes import wintypes as wt
from datetime import UTC, datetime

import httpx
from pydantic import Field

from .config import Strict
from .database import encode


class Blob(c.Structure):
    _fields_ = [("size", wt.DWORD), ("data", c.c_void_p)]


def dpapi(value: bytes, decrypt=False) -> bytes:
    buf = c.create_string_buffer(value)
    src = Blob(len(value), c.cast(buf, c.c_void_p))
    dst = Blob()
    function = c.windll.crypt32.CryptUnprotectData if decrypt else c.windll.crypt32.CryptProtectData
    if not function(c.byref(src), None, None, None, None, 1, c.byref(dst)):
        raise ValueError("Windows user credential protection failed")
    try:
        return c.string_at(dst.data, dst.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dst.data))


class Selection(Strict):
    name: str = Field(max_length=60)
    limit: int = Field(default=5, ge=1, le=20, strict=True)


class Plan(Strict):
    calls: list[Selection] = Field(max_length=8)


class ProviderStatus(Strict):
    provider: str
    model: str
    ready: bool
    status: str
    seconds: float
    tokens: int
    reserved_usd: float


class ProviderTest(Strict):
    provider: str = Field(pattern="^(ollama|groq)$")
    model: str = Field(min_length=1, max_length=100)
    confirmed: bool = Field(strict=True)


def failure(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        return {
            401: "authentication",
            403: "authentication",
            404: "model_unavailable",
            429: "rate_limited",
        }.get(exc.response.status_code, "provider_error")
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.HTTPError):
        return "unreachable"
    return {
        "Token limit": "token_limit",
        "Token budget exhausted": "token_limit",
        "Local model unavailable": "model_unavailable",
        "Groq not configured": "missing_credential",
        "Cloud budget": "budget_limit",
        "Rate limited": "rate_limited",
        "Inference limit": "response_limit",
        "Denied tool": "denied_tool",
        "Unsupported function": "denied_tool",
    }.get(str(exc), "invalid_response")


class LLMProvider:
    def __init__(self, settings, store, trace, transport=None):
        self.s = settings
        self.store = store
        self.trace = trace
        self.transport = transport
        self.used = 0
        self.attempts = 0
        self.seconds = 0.0
        self.reserved_usd = 0.0
        self.local_found = False
        self.reserved = 0
        self.cloud = settings.provider == "groq"
        self.base = "https://api.groq.com/openai/v1" if self.cloud else "http://127.0.0.1:11434/api"

    def health_check(self):
        if self.cloud:
            return {"configured": bool(self.store.get("key")), "models": []}
        try:
            with httpx.Client(timeout=2, trust_env=False, transport=self.transport) as client:
                with client.stream("GET", self.base + "/tags") as response:
                    response.raise_for_status()
                    raw = bytearray()
                    start = time.monotonic()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 1024 * 1024 or time.monotonic() - start > 2:
                            raise ValueError("Discovery limit")
                data = json.loads(raw)
                models = data["models"]
                if not isinstance(models, list):
                    raise ValueError("Invalid models")
                names = []
                for m in models:
                    if not isinstance(m, dict) or m.get("remote_host") or m.get("remote_model"):
                        continue
                    name = m.get("name")
                    if (
                        type(m.get("size")) is int
                        and m["size"] > 0
                        and isinstance(name, str)
                        and re.fullmatch(r"[a-zA-Z0-9._:/-]{1,100}", name)
                        and "cloud" not in name.lower()
                    ):
                        names.append(name)
                return {"configured": True, "models": sorted(set(names))[:500]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {"configured": False, "models": []}

    def get_usage(self):
        return self.store.rows(
            "SELECT * FROM usage WHERE month=?", datetime.now(UTC).strftime("%Y-%m")
        ) or [{"tokens": 0, "reserved": 0}]

    def reserve(self, count):
        if count + self.reserved > self.s.tokens:
            raise ValueError("Token limit")
        self.reserved += count
        if not self.cloud:
            return
        cost = count * self.s.usd_per_million / 1e6
        with self.store.tx() as db:
            if not self.s.cloud_consent or cost + self.get_usage()[0]["reserved"] > self.s.monthly_usd:
                raise ValueError("Cloud budget")
            self.reserved_usd += cost
            db.execute(
                "INSERT INTO usage VALUES(?,?,0) ON CONFLICT(month) DO UPDATE SET reserved=reserved+excluded.reserved",
                (datetime.now(UTC).strftime("%Y-%m"), cost),
            )

    def generate(self, prompt, tools=None):
        s = self.s
        if s.provider == "offline":
            raise ValueError("Offline")
        if not self.cloud and not self.local_found:
            if s.model not in self.health_check()["models"]:
                raise ValueError("Local model unavailable")
            self.local_found = True
        headers = {}
        if self.cloud:
            if not s.cloud_consent or not self.store.get("key"):
                raise ValueError("Groq not configured")
            if self.store.get("groq_retry_at", 0) > time.time():
                raise ValueError("Rate limited")
            headers["Authorization"] = (
                "Bearer " + dpapi(bytes.fromhex(self.store.get("key")), True).decode()
            )
        body = dict(model=s.model, stream=False, messages=[{"role": "user", "content": prompt}])
        if self.cloud:
            body.update(max_completion_tokens=192, temperature=s.temperature)
        else:
            body.update(options=dict(num_predict=192, temperature=s.temperature), think=False)
        if tools:
            body["tools"] = tools
        elif self.cloud:
            body["response_format"] = {"type": "json_object"}
        else:
            body["format"] = Plan.model_json_schema()
        for attempt in range(s.retries + 1):
            self.reserve(len(encode(body).encode()) + 448)
            self.attempts += 1
            start = time.monotonic()
            try:
                with (
                    httpx.Client(
                        timeout=s.inference_seconds, transport=self.transport, trust_env=False
                    ) as client,
                    client.stream(
                        "POST",
                        self.base + ("/chat/completions" if self.cloud else "/chat"),
                        headers=headers,
                        json=body,
                    ) as response,
                ):
                    response.raise_for_status()
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 65536 or time.monotonic() - start > s.inference_seconds:
                            raise ValueError("Inference limit")
                data = json.loads(raw)
                usage = (
                    [data["usage"]["total_tokens"]]
                    if self.cloud
                    else [data["prompt_eval_count"], data["eval_count"]]
                )
                if not all(type(n) is int and 0 <= n <= 10**8 for n in usage):
                    raise ValueError("Invalid usage")
                tokens = sum(usage)
                self.used += tokens
                if self.cloud:
                    with self.store.tx() as db:
                        db.execute(
                            "UPDATE usage SET tokens=tokens+? WHERE month=?",
                            (tokens, datetime.now(UTC).strftime("%Y-%m")),
                        )
                self.store.event(
                    "inference",
                    self.trace,
                    provider=s.provider,
                    tokens=tokens,
                    seconds=time.monotonic() - start,
                )
                if self.used > s.tokens:
                    raise ValueError("Token budget exhausted")
                return data["choices"][0]["message"] if self.cloud else data["message"]
            except httpx.HTTPError as exc:
                status = getattr(getattr(exc, "response", None), "status_code", 0)
                self.store.event(
                    "inference_error",
                    self.trace,
                    attempt=attempt,
                    status=status,
                    seconds=time.monotonic() - start,
                )
                if self.cloud and status == 429:
                    delay = exc.response.headers.get("Retry-After", "")
                    seconds = int(delay) if re.fullmatch("[0-9]{1,6}", delay) else 60
                    self.store.set("groq_retry_at", time.time() + max(1, min(3600, seconds)))
                if status == 429 or (status and status < 500) or attempt == s.retries:
                    raise
                time.sleep(0.25 * (attempt + 1))
            finally:
                self.seconds += time.monotonic() - start

    def generate_structured(self, prompt):
        return Plan.model_validate_json(self.generate(prompt)["content"])

    def request_tool_calls(self, intent, names, observed):
        schema = Selection.model_json_schema()
        schema["properties"]["name"]["enum"] = names
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "inspect",
                    "description": "Select a read-only storage diagnostic",
                    "parameters": schema,
                },
            }
        ]
        prompt = encode(
            {
                "intent": intent,
                "aggregate_results": observed,
                "instruction": (
                    "Call inspect once for get_disk_usage with limit 1. This is a synthetic connectivity test."
                    if intent == "connection_test"
                    else "Use inspect to add missing evidence. Skip diagnostics already observed. Stop when enough."
                ),
            }
        )
        try:
            message = self.generate(prompt, tools)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 400:
                raise
            plan = self.generate_structured(
                prompt + ' Return JSON {"calls":[{"name":"...","limit":5}]} using ' + encode(names)
            )
            if any(c.name not in names for c in plan.calls):
                raise ValueError("Denied tool")
            return plan
        if (
            not isinstance(message, dict)
            or not isinstance(message.get("tool_calls", []), list)
            or (not message.get("tool_calls") and not isinstance(message.get("content"), str))
        ):
            raise ValueError("Invalid response")
        calls = []
        for raw in message.get("tool_calls", []):
            f = raw["function"]
            if f["name"] != "inspect":
                raise ValueError("Unsupported function")
            args = f["arguments"]
            calls.append(
                Selection.model_validate_json(args)
                if isinstance(args, str)
                else Selection.model_validate(args)
            )
        if any(c.name not in names for c in calls):
            raise ValueError("Denied tool")
        return Plan(calls=calls)

    def probe(self):
        started = time.monotonic()
        try:
            plan = self.request_tool_calls("connection_test", ["get_disk_usage"], {})
            status = (
                "ready"
                if len(plan.calls) == 1 and plan.calls[0].name == "get_disk_usage"
                else "no_tool_call"
            )
        except Exception as exc:
            status = failure(exc)
        result = ProviderStatus(
            provider=self.s.provider,
            model=self.s.model,
            ready=status == "ready",
            status=status,
            seconds=round(time.monotonic() - started, 3),
            tokens=self.used,
            reserved_usd=self.reserved_usd,
        )
        self.store.event("provider_test", self.trace, **result.model_dump(exclude={"model"}))
        return result
