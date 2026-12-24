"""Validate the local HTTP envelope before dispatch, including parameterless commands."""

import json
import math
import secrets

from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse

PUBLIC = {"/", "/index.html", "/app.css", "/app.js"}
MAX_REQUEST = 65536
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; form-action 'none'",
}


def error(status, message):
    return JSONResponse({"detail": message}, status_code=status)


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Repeated JSON key")
        result[key] = value
    return result


def finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite number")
    return number


def validate_values(value, depth=0):
    if depth > 32:
        raise ValueError("JSON nesting limit")
    if isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, dict):
        for key, item in value.items():
            key.encode("utf-8")
            validate_values(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            validate_values(item, depth + 1)


async def reject(request: Request, host: str, token: str):
    h = request.headers
    if (
        h.getlist("host") != [host]
        or h.getlist("origin") not in ([], ["http://" + host])
        or h.getlist("sec-fetch-site") not in ([], ["same-origin"], ["none"])
    ):
        return error(403, "Local requests only")
    path = request.url.path
    if path in PUBLIC and request.method in {"GET", "HEAD"}:
        return None
    if not path.startswith("/api/"):
        return error(404, "Unavailable resource")
    keys = h.getlist("x-guardian")
    if not token or len(keys) != 1 or not secrets.compare_digest(keys[0].encode(), token.encode()):
        return error(403, "Reopen DiskGuardian from its launcher")
    if len(request.query_params.multi_items()) != len(request.query_params):
        return error(400, "Repeated query parameter")
    if "transfer-encoding" in h or "content-encoding" in h:
        return error(400, "Unsupported request encoding")
    if request.method == "GET":
        if h.getlist("content-length") not in ([], ["0"]):
            return error(400, "Unexpected request body")
        return None
    if request.method != "POST":
        return error(405, "Unsupported method")
    length = h.get("content-length", "")
    if (
        len(h.getlist("content-length")) != 1
        or len(length) > 6
        or not length.isascii()
        or not length.isdecimal()
        or int(length) > MAX_REQUEST
        or len(h.getlist("content-type")) != 1
        or h["content-type"].partition(";")[0].strip().lower() != "application/json"
    ):
        return error(400, "Expected a small JSON request")
    try:
        body = await request.body()
        if len(body) != int(length):
            return error(400, "Request length mismatch")
        # FastAPI reads the same cached bytes. Validate nested keys before its normal decoder.
        data = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=unique_fields,
            parse_float=finite,
            parse_constant=finite,
        )
        if not isinstance(data, dict):
            return error(422, "Expected a JSON object")
        validate_values(data)
    except (ValueError, RecursionError, ClientDisconnect):
        return error(400, "Invalid or ambiguous JSON request")
    return None
