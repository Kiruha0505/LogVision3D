"""Write-only HTTP/JSON ingress for a single trusted installation."""

import json
import os
import re
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from . import storage as db
from .models import Log
from . import sources

MODE = os.getenv("LOGVISION_MODE", "demo")
if MODE not in ("demo", "live"):
    raise RuntimeError("Unknown LOGVISION_MODE")
LIVE = MODE == "live"
TOKEN = os.getenv("INGEST_TOKEN", "")
if LIVE and len(TOKEN) < 32:
    raise RuntimeError("Run setup.py live before starting the API")

router = APIRouter()
LIMIT = 2 * 1024 * 1024


def authorize(request):
    value = request.headers.get("authorization", "")
    if TOKEN and os.getenv("ALLOW_SHARED_INGEST", "1") == "1" and secrets.compare_digest(
        value.encode(), ("Bearer " + TOKEN).encode()
    ):
        return "shared", None
    if not value.startswith("Bearer "):
        raise HTTPException(401, "Invalid source token")
    return sources.lookup(value[7:])


def attributes(items):
    return {a["key"]: a["value"].get("stringValue", "") for a in items}


def level(record):
    number = int(record.get("severityNumber", 0))
    if number:
        if not 1 <= number <= 24:
            raise ValueError
        return (
            "CRITICAL"
            if number >= 21
            else "ERROR"
            if number >= 17
            else "WARN"
            if number >= 13
            else "INFO"
        )
    text = record.get("severityText") or record["body"]["stringValue"][:128]
    match = re.search(
        r"\b(FATAL|CRITICAL|PANIC|ERROR|ERR|WARNING|WARN|INFO|DEBUG|TRACE)\b",
        text.upper(),
    )
    name = match[1] if match else "INFO"
    return {
        "FATAL": "CRITICAL",
        "PANIC": "CRITICAL",
        "ERR": "ERROR",
        "WARNING": "WARN",
        "DEBUG": "INFO",
        "TRACE": "INFO",
    }.get(name, name)


def convert(payload):
    for group in payload["resourceLogs"]:
        attrs = attributes(group.get("resource", {}).get("attributes", []))
        for scope in group["scopeLogs"]:
            for rec in scope["logRecords"]:
                fields = attributes(rec.get("attributes", []))
                meta = {}
                trace = rec.get("traceId", "")
                if trace and not re.fullmatch("[0-9a-fA-F]{32}", trace):
                    raise ValueError
                if trace and int(trace, 16):
                    meta["trace_id"] = trace.lower()
                if attrs.get("host.name"):
                    meta["host"] = attrs["host.name"]
                ns = int(rec.get("timeUnixNano", 0)) or int(
                    rec.get("observedTimeUnixNano", 0)
                )
                ts = (
                    datetime(1970, 1, 1, tzinfo=UTC)
                    + timedelta(microseconds=ns // 1000)
                    if ns
                    else datetime.now(UTC)
                )
                service = (
                    attrs.get("service.name") or fields.get("service.name") or "unknown"
                )
                service = re.sub(r"[^a-zA-Z0-9._-]", "_", service)[:60]
                yield Log(
                    service=service,
                    level=level(rec),
                    timestamp=ts,
                    message=rec["body"]["stringValue"],
                    metadata=meta,
                )


@router.post("/v1/logs")
async def receive(request: Request):
    from starlette.concurrency import run_in_threadpool
    source = await run_in_threadpool(authorize, request)
    if (
        request.headers.get("content-type", "").split(";")[0].strip()
        != "application/json"
        or request.headers.get("content-encoding", "identity") != "identity"
    ):
        raise HTTPException(415, "Use uncompressed OTLP/HTTP JSON")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > LIMIT:
            raise HTTPException(413, "Request too large")
        data.extend(chunk)
    from .main import enqueue

    try:
        rows = []
        for record in convert(json.loads(data)):
            rows.append(record.normalized())
            if len(rows) > 1000:
                raise HTTPException(413, "Max 1000 records")
        if not rows:
            raise ValueError
        json.dumps(rows, ensure_ascii=False).encode()
    except (
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
        AttributeError,
        OverflowError,
        ValidationError,
    ):
        raise HTTPException(400, "Invalid OTLP log batch") from None
    await run_in_threadpool(enqueue, rows, source, request.headers.get("idempotency-key"), data)
    return {}
