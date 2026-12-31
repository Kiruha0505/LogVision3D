import asyncio
import hashlib
import re
import json
import secrets
import time
from contextlib import asynccontextmanager

import psycopg
import redis.asyncio as redis
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from . import access, accounts, incidents, ingress, sources
from . import storage as db
from .admin import router as admin_router
from .dashboards import router as dashboards
from .generator import SCENARIOS
from .models import Demo, Log, Mode
from .summary import summarize
from .views import CurrentViews


@asynccontextmanager
async def lifespan(app):
    db.setup()
    if ingress.LIVE:
        access.seed()
    yield


app = FastAPI(title="LogVision 3D", version="1.0", lifespan=lifespan)


@app.exception_handler(db.ReadPressure)
async def read_pressure(request, exc):
    return JSONResponse(
        {"detail": "Хранилище временно перегружено. Повторите запрос позже."},
        status_code=503,
        headers={"Retry-After": "2"},
    )


@app.exception_handler(RequestValidationError)
async def safe_validation(request, exc):
    return JSONResponse(
        {"detail": "Проверьте формат и значения полей"}, status_code=422
    )


if ingress.LIVE:
    app.include_router(ingress.router)

public = APIRouter(prefix="/api/v1")
public.include_router(accounts.router)
if ingress.LIVE:
    public.include_router(access.router)
    public.include_router(sources.router)
api = APIRouter(prefix="/api/v1", dependencies=[Depends(accounts.current)])
api.include_router(dashboards)
api.include_router(incidents.router)
api.include_router(admin_router)


@app.get("/health")
def health():
    return {
        "ok": db.bus.ping(),
        "queue": db.bus.xlen(db.STREAM),
        "error": db.bus.get("error"),
    }


@app.get("/ready/{stage}")
def readiness(stage: str):
    if stage not in ("ingest", "analysis"):
        raise HTTPException(404)
    try:
        if stage == "ingest":
            ready = bool(
                db.bus.exists("writer:alive")
                and not db.bus.get("writer:error")
                and db.bus.xlen(db.STREAM) < 128
            )
        else:
            stamp = int(db.bus.get("analysis:stamp") or 0)
            ready = not db.bus.get("error") and 0 <= time.time() * 1000 - stamp < max(
                45000, db.REFRESH * 3000
            )
    except db.redis.RedisError:
        ready = False
    return JSONResponse({"ready": ready}, status_code=200 if ready else 503)


def ingestion_access(request: Request):
    if ingress.LIVE:
        return ingress.authorize(request)
    token = request.headers.get("x-generator-key", "")
    if token and secrets.compare_digest(
        token.encode(), (db.bus.get("generator:key") or "").encode()
    ):
        db.bus.set("generator:alive", "1", ex=30)
        return
    accounts.writer(request, accounts.current(request))


@public.post("/logs", status_code=202)
def ingest(logs: Log | list[Log], request: Request, source=Depends(ingestion_access)):
    records = logs if isinstance(logs, list) else [logs]
    if not 1 <= len(records) <= 1000:
        raise HTTPException(422, "Пачка от 1 до 1000 событий")
    rows = [r.normalized() for r in records]
    key = request.headers.get("idempotency-key")
    payload = None
    if key and ingress.LIVE:
        payload = json.dumps(
            [r.model_dump(mode="json", exclude_unset=True) for r in records],
            sort_keys=True,
        ).encode()
    return enqueue(rows, source, key, payload)


def enqueue(rows, source=None, key=None, payload=None):
    batch = json.dumps(rows, ensure_ascii=False).encode()
    if ingress.LIVE:
        uid, allowed = source or ("shared", None)
        if allowed is not None and any(r["service"] not in allowed for r in rows):
            raise HTTPException(403, "Источник не имеет доступа к этому сервису")
        if key is not None and not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", key):
            raise HTTPException(422, "Недопустимый Idempotency-Key")
        if len(batch) > 4 * 1024 * 1024:
            raise HTTPException(413, "Split batch")
        # Check and append in one Redis operation, even under concurrent POSTs.
        if key:
            # One operation for both admission and receipt. Keep the original IDs.
            receipt = "ingest:" + uid + ":" + hashlib.sha256(key.encode()).hexdigest()
            fingerprint = hashlib.sha256(payload).hexdigest()
            result = json.dumps({"accepted": len(rows), "ids": [r["id"] for r in rows]})
            added = db.bus.eval(
                """local old=redis.call('GET',KEYS[2])
                   if old then
                     if string.sub(old,1,64) ~= ARGV[1] then return -1 end
                     return string.sub(old,65)
                   end
                   if redis.call('XLEN',KEYS[1]) >= 128 then return 0 end
                   redis.call('XADD',KEYS[1],'*','batch',ARGV[3])
                   redis.call('SET',KEYS[2],ARGV[1]..ARGV[2],'EX',300)
                   return 1""",
                2,
                db.STREAM,
                receipt,
                fingerprint,
                result,
                batch,
            )
            if added == -1:
                raise HTTPException(
                    409, "Idempotency-Key уже использован для другого пакета"
                )
            if isinstance(added, (str, bytes)):
                return json.loads(added)
        else:
            added = db.bus.eval(
                """if redis.call('XLEN',KEYS[1]) >= 128 then return 0 end
                   redis.call('XADD',KEYS[1],'*','batch',ARGV[1])
                   return 1""",
                1,
                db.STREAM,
                batch,
            )
        if not added:
            raise HTTPException(503, "Queue full", headers={"Retry-After": "5"})
        if allowed is not None:
            db.bus.set("source:last:" + uid, str(int(time.time() * 1000)))
    else:
        db.bus.xadd(db.STREAM, {"batch": batch.decode()})
    db.bus.set("last_ingest", str(int(time.time() * 1000)))
    db.bus.set("received", "1")
    return {"accepted": len(rows), "ids": [r["id"] for r in rows]}


@public.get("/demo")
def demo():
    if ingress.LIVE:
        return dict(
            live=True,
            mode="live",
            scenarios={},
            paused=False,
            rate=0,
            last=db.bus.get("last_ingest"),
        )
    return dict(
        **json.loads(db.bus.get("demo")),
        empty=not db.bus.exists("received"),
        scenarios=SCENARIOS,
    )


@api.post("/demo")
def control(config: Demo, user: accounts.Admin):
    if ingress.LIVE:
        raise HTTPException(403, "Live mode")
    if config.mode not in SCENARIOS:
        raise HTTPException(422, "Неизвестный сценарий")
    previous = demo()
    now = time.time()
    state = dict(
        **config.model_dump(),
        since=previous["since"] if previous["mode"] == config.mode else now,
    )
    payload = json.dumps(state)
    with psycopg.connect(db.PG) as conn:
        db.audit(
            conn,
            user,
            "Эмулятор",
            f"{config.mode} · {config.rate}/с · пауза={config.paused}",
        )
        conn.execute(
            "INSERT INTO history VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (int(now * 1000), config.mode, payload),
        )
    db.bus.set("demo", payload)
    return demo()


@api.get("/history")
def history():
    with psycopg.connect(db.PG) as conn:
        return [
            dict(stamp=stamp, items=metrics["semantic"]["clusters"], **metrics)
            for stamp, metrics in conn.execute(
                "SELECT stamp, payload->'metrics' FROM snapshots ORDER BY stamp DESC LIMIT 310"
            )
        ]


def require_snapshot(stamp):
    data = db.snapshot(stamp)
    if not data:
        raise HTTPException(404 if stamp else 503, "Снимок недоступен")
    return data


# Authorization runs before the endpoint. Cache only shared, current views.
# Independent stripes keep slow filters from blocking all other requests.
_views = CurrentViews()


def current_clusters(mode, minutes, service, level):
    def build(generation, error):
        data = _views.current(generation, lambda: require_snapshot(None))
        result = summarize(data, mode, minutes, service, level)
        raw = JSONResponse({**result, "error": error, "refresh": db.REFRESH}).body
        return str(data["stamp"]), raw

    body = _views.read(
        (mode, minutes, service, level),
        lambda: db.bus.mget("analysis:stamp", "error"),
        build,
    )
    return Response(body, media_type="application/json")


@api.get("/clusters")
def clusters(
    mode: Mode = "semantic",
    minutes: int = Query(15, ge=1, le=60),
    service: str = "",
    level: str = "",
    stamp: int | None = None,
):
    if stamp is None and len(service) <= 60 and len(level) <= 8:
        return current_clusters(mode, minutes, service, level)
    data = require_snapshot(stamp)
    result = summarize(data, mode, minutes, service, level)
    return dict(**result, error=db.bus.get("error"), refresh=db.REFRESH)


@api.get("/anomalies")
def anomalies(
    mode: Mode = "semantic",
    minutes: int = Query(15, ge=1, le=60),
    stamp: int | None = None,
):
    return summarize(require_snapshot(stamp), mode, minutes)["anomalies"]


def group_by_id(data, mode, gid):
    group = next((g for g in data["groups"][mode] if g["id"] == gid), None)
    if not group:
        raise HTTPException(404, "Кластер не найден")
    return group


@api.get("/clusters/{gid}/wordcloud")
def words(gid: str, mode: Mode = "semantic", stamp: int | None = None):
    return group_by_id(require_snapshot(stamp), mode, gid)["words"]


def read_logs(where, params, limit, offset, *, oldest=False, prefilter=False):
    direction = "ASC" if oldest else "DESC"
    rows = db.query(
        """SELECT id,ts,level,service,message,metadata,key FROM logs FINAL """
        + ("PREWHERE " if prefilter else "WHERE ")
        + where
        + f" ORDER BY ts {direction},id {direction}"
        + " LIMIT {limit:UInt32} OFFSET {offset:UInt32} FORMAT JSONEachRow",
        dict(**params, limit=limit, offset=offset),
    )
    for row in rows:
        row.update(ts=int(row["ts"]), metadata=json.loads(row["metadata"]))
    return rows


@api.get("/traces")
def trace(
    trace_id: str = Query(min_length=1, max_length=256),
    after_ts: int | None = Query(None, ge=0, le=253402300799999),
    after_id: str | None = Query(None, min_length=1, max_length=64),
):
    if (after_ts is None) != (after_id is None):
        raise HTTPException(422, "Incomplete cursor")
    suffix = ""
    params = {"trace": trace_id}
    if after_id:
        suffix = " AND (ts,id) > ({at:UInt64},{last:String})"
        params.update(at=after_ts, last=after_id)
    return read_logs(
        "JSONExtractString(metadata,'trace_id')={trace:String}" + suffix,
        params,
        201,
        0,
        oldest=True,
        prefilter=True,
    )


@api.get("/activity")
def activity(
    stamp: int = Query(ge=172800000, le=253402300799999),
    minutes: int = 60,
):
    if minutes not in (15, 60, 360, 1440):
        raise HTTPException(422, "Доступны интервалы 15, 60, 360 и 1440 минут")
    step = minutes * 60000 // 30
    # Both windows use (start, end], matching the journal exactly.
    rows = db.query(
        """SELECT service, level, 59 - intDiv({end:UInt64} - ts, {step:UInt64}) AS slot,
                  count() AS n
           FROM logs FINAL WHERE ts > {start:UInt64} AND ts <= {end:UInt64}
           GROUP BY service, level, slot FORMAT JSONEachRow""",
        {"start": stamp - step * 60, "end": stamp, "step": step},
    )
    series = {}
    for row in rows:
        levels = series.setdefault(row["service"], {})
        levels.setdefault(row["level"], [0] * 60)[int(row["slot"])] = int(row["n"])
    return {"stamp": stamp, "minutes": minutes, "step": step, "series": series}


def topic_map(snapshot):
    """Use one frozen semantic dictionary for both periods and the journal."""
    titles = {"Без темы": 0}
    pairs = {}
    for group in snapshot["groups"]["semantic"]:
        index = titles.setdefault(group["title"], len(titles))
        for key in group["keys"]:
            pairs[key] = index
    if not pairs:
        return list(titles), "toUInt64(0)"
    # Only server-generated SHA prefixes and numeric indexes enter SQL.
    keys = ",".join("'" + k + "'" for k in pairs)
    ids = ",".join(map(str, pairs.values()))
    expr = f"if(level='INFO',0,transform(key,[{keys}],[{ids}],toUInt64(0)))"
    return list(titles), expr


@api.get("/chart")
def chart(stamp: int, minutes: int = 60, contains: str = Query("", max_length=120)):
    if minutes not in (15, 60, 360, 1440):
        raise HTTPException(422, "Недопустимый интервал")
    titles, expr = topic_map(require_snapshot(stamp))
    step = minutes * 2000
    params = {"start": stamp - 60 * step, "end": stamp, "step": step}
    condition = ""
    if contains:
        condition = " AND positionCaseInsensitiveUTF8(message,{needle:String})>0"
        params["needle"] = contains
    rows = db.query(
        "SELECT service, level, "
        + expr
        + """ AS topic,
           59 - intDiv({end:UInt64} - ts, {step:UInt64}) AS slot, count() AS n
           FROM logs FINAL WHERE ts > {start:UInt64} AND ts <= {end:UInt64}"""
        + condition
        + " GROUP BY service, level, topic, slot FORMAT JSONEachRow",
        params,
    )
    series = {}
    for row in rows:
        key = (row["service"], row["level"], int(row["topic"]))
        series.setdefault(key, [0] * 60)[int(row["slot"])] = int(row["n"])
    return dict(
        stamp=stamp,
        step=step,
        titles=titles,
        series=[
            dict(service=s, level=l, topic=t, counts=counts)
            for (s, l, t), counts in series.items()
        ],
    )


@api.get("/logs")
@api.get("/clusters/{gid}/logs")
def logs(
    gid: str = "",
    mode: Mode = "semantic",
    minutes: int = Query(15, ge=1, le=60),
    service: str = "",
    level: str = "",
    q: str = Query("", max_length=200),
    stamp: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1000000),
    oldest: bool = False,
    typical: bool = False,
    seconds: int | None = Query(None, ge=1, le=3600),
    errors_only: bool = False,
    dictionary: int | None = None,
    topics: list[int] = Query(default=[], max_length=1501),
    services: list[str] = Query(default=[], max_length=100),
    levels: list[str] = Query(default=[], max_length=4),
    contains: str = Query("", max_length=120),
):
    end = stamp or int(time.time() * 1000)
    where = ["ts>{start:UInt64} AND ts<={end:UInt64}"]
    params = {"start": end - minutes * 60000, "end": end}
    if gid:
        data = require_snapshot(stamp)
        group = group_by_id(data, mode, gid)
        params.update(start=data["stamp"] - minutes * 60000, end=data["stamp"])
        # Ключи - серверные hex-идентификаторы.
        where.append(
            "key IN ("
            + ",".join("'" + k + "'" for k in group["keys"])
            + ") AND level!='INFO'"
        )
    if seconds is not None:
        params["start"] = max(0, params["end"] - seconds * 1000)
    if errors_only:
        where.append("level IN ('ERROR','CRITICAL')")
    if topics:
        if not dictionary:
            raise HTTPException(422, "Укажите снимок для фильтра по темам")
        _, expr = topic_map(require_snapshot(dictionary))
        where.append(expr + " IN (" + ",".join(map(str, topics)) + ")")
    for column, choices in (("service", services), ("level", levels)):
        if choices:
            names = [column + str(i) for i in range(len(choices))]
            params.update(zip(names, choices))
            where.append(
                column + " IN (" + ",".join("{" + n + ":String}" for n in names) + ")"
            )
    if contains:
        where.append("positionCaseInsensitiveUTF8(message,{needle:String})>0")
        params["needle"] = contains
    for field, value in (("service", service), ("level", level)):
        if value:
            where.append(field + "={" + field + ":String}")
            params[field] = value
    if q:
        where.append(
            "positionCaseInsensitiveUTF8(concat(message,service,metadata),{q:String})>0"
        )
        params["q"] = q
    if typical:
        where.append(
            "key IN (SELECT key FROM logs FINAL WHERE "
            + " AND ".join(where)
            + " GROUP BY key ORDER BY count() DESC, key LIMIT 1)"
        )
    rows = read_logs(" AND ".join(where), params, limit, offset, oldest=oldest)
    if gid:
        for row in rows:
            row["xyz"] = group.get("coordinates", {}).get(row["key"])
    return rows


@api.get("/logs/{log_id}")
def log(log_id: str):
    # Filter immutable event IDs before loading message bodies across all partitions.
    rows = read_logs("id={id:String}", {"id": log_id}, 1, 0, prefilter=True)
    if not rows:
        raise HTTPException(404, "Событие не найдено")
    return rows[0]


@api.get("/logs/{log_id}/context")
def log_context(log_id: str):
    anchor = log(log_id)
    params = {
        "svc": anchor["service"],
        "ts": anchor["ts"],
        "id": log_id,
        "start": max(0, anchor["ts"] - 300000),
        "end": anchor["ts"] + 300000,
    }
    scope = "service={svc:String} AND ts BETWEEN {start:UInt64} AND {end:UInt64} AND (ts,id)"
    position = "({ts:UInt64},{id:String})"
    before = read_logs(scope + "<" + position, params, 5, 0)
    after = read_logs(scope + ">" + position, params, 5, 0, oldest=True)
    return [*reversed(before), anchor, *after]


@app.websocket("/ws/metrics")
async def updates(socket: WebSocket):
    key = accounts.session_key(socket.cookies.get(accounts.COOKIE, ""))
    async with (
        redis.Redis.from_url(db.REDIS, decode_responses=True) as client,
        client.pubsub() as channel,
    ):
        if not await asyncio.to_thread(accounts.resolve_session, await client.get(key)):
            await socket.close(code=1008)
            return
        await socket.accept()
        await channel.subscribe(db.CHANNEL)
        try:
            while True:
                message = await channel.get_message(
                    ignore_subscribe_messages=True, timeout=15
                )
                if not await asyncio.to_thread(
                    accounts.resolve_session, await client.get(key)
                ):
                    await socket.close(code=1008)
                    return
                if message:
                    await socket.send_json(
                        {"event": db.CHANNEL, "stamp": int(message["data"])}
                    )
                else:
                    await socket.send_json({"event": "heartbeat"})
        except (WebSocketDisconnect, RuntimeError, OSError):
            return


app.include_router(public)
app.include_router(api)
