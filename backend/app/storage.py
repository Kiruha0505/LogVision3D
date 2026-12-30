"""Хранилища и очередь. Одна группа обработки, повторная запись безопасна по id."""

import json
import os
import secrets
import time

import httpx
import psycopg
import redis

URL = os.environ.get("CH_URL", "http://localhost:8123")
PG = os.getenv("PG_DSN", "postgresql://vision@localhost/vision")
REDIS = os.getenv("REDIS_URL", "redis://localhost:6379")
DAYS = max(1, int(os.getenv("RETENTION_DAYS", "7")))
REFRESH = max(3, int(os.getenv("REFRESH", "10")))
bus = redis.Redis.from_url(REDIS, decode_responses=True)
http = httpx.Client(auth=("vision", os.getenv("CH_PASSWORD", "")), timeout=40)
STREAM = "logs_processing"
CHANNEL = "cluster:updated"


class ReadPressure(RuntimeError):
    """The database refused a read because its memory budget was exhausted."""


def query(sql, params=None, rows=None):
    try:
        return _execute(sql, params, rows)
    except ReadPressure:
        # A concurrent merge can temporarily exhaust the server budget.
        # Retry SELECT once, using smaller blocks and a single thread.
        time.sleep(0.15 + secrets.randbelow(151) / 1000)
        return _execute(sql, params, rows, compact=True)


def _execute(sql, params, rows, compact=False):
    data = ""
    if rows is not None:
        data = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    response = http.post(
        URL,
        params={
            "query": sql,
            "max_threads": 1 if compact else 2,
            "max_block_size": 2048 if compact else 8192,
            **{"param_" + k: v for k, v in (params or {}).items()},
        },
        content=data.encode(),
    )
    if not response.is_success:
        if (
            rows is None
            and sql.lstrip().upper().startswith("SELECT ")
            and response.headers.get("X-ClickHouse-Exception-Code") == "241"
        ):
            raise ReadPressure("ClickHouse read temporarily unavailable")
        raise RuntimeError(f"ClickHouse HTTP {response.status_code}")
    return [json.loads(line) for line in response.text.splitlines() if line]


def setup():
    query(f"""CREATE TABLE IF NOT EXISTS logs (
             id String, ts UInt64, service LowCardinality(String), level LowCardinality(String),
             message String, metadata String, text String, key String,
             created DateTime DEFAULT toDateTime(intDiv(ts,1000)))
             ENGINE=ReplacingMergeTree PARTITION BY toDate(created) ORDER BY (ts,id)
             TTL created + INTERVAL {DAYS} DAY""")
    query(f"""CREATE TABLE IF NOT EXISTS embeddings (
             key String, vector Array(Float32), created DateTime DEFAULT now())
             ENGINE=ReplacingMergeTree ORDER BY key TTL created + INTERVAL {DAYS} DAY""")
    with psycopg.connect(PG) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS dashboards (
                     id UUID PRIMARY KEY, name TEXT NOT NULL, panels JSONB NOT NULL,
                     revision BIGINT NOT NULL DEFAULT 1,
                     updated TIMESTAMPTZ NOT NULL DEFAULT now())""")
        conn.execute("""CREATE TABLE IF NOT EXISTS accounts (
                     id UUID PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt BYTEA NOT NULL,
                     digest BYTEA NOT NULL, home UUID REFERENCES dashboards(id) ON DELETE SET NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS incidents (
            id UUID PRIMARY KEY, source JSONB UNIQUE NOT NULL, summary JSONB NOT NULL,
            assignee UUID REFERENCES accounts(id) ON DELETE SET NULL,
            resolved BOOLEAN NOT NULL DEFAULT FALSE, note TEXT NOT NULL DEFAULT '',
            revision BIGINT NOT NULL DEFAULT 1, updated TIMESTAMPTZ NOT NULL DEFAULT now())""")
        conn.execute("""CREATE TABLE IF NOT EXISTS chart_templates (
                     owner UUID PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
                     revision BIGINT NOT NULL, items JSONB NOT NULL)""")
        conn.execute("""ALTER TABLE dashboards ADD COLUMN IF NOT EXISTS owner UUID
                     REFERENCES accounts(id) ON DELETE CASCADE""")
        conn.execute("""ALTER TABLE accounts
                     ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'developer'
                       CHECK (role IN ('admin','developer','observer')),
                     ADD COLUMN IF NOT EXISTS blocked BOOLEAN NOT NULL DEFAULT false,
                     ADD COLUMN IF NOT EXISTS pending BOOLEAN NOT NULL DEFAULT false,
                     ADD COLUMN IF NOT EXISTS epoch BIGINT NOT NULL DEFAULT 0""")
        conn.execute("""CREATE TABLE IF NOT EXISTS access_codes (
            id UUID PRIMARY KEY, digest BYTEA UNIQUE NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('setup','invite','activate','reset')),
            username TEXT UNIQUE NOT NULL, role TEXT NOT NULL,
            issuer UUID REFERENCES accounts(id) ON DELETE CASCADE, issuer_epoch BIGINT,
            subject UUID REFERENCES accounts(id) ON DELETE CASCADE, subject_epoch BIGINT,
            expires TIMESTAMPTZ NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS audit (
                     id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ NOT NULL DEFAULT now(),
                     actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS runtime_settings (
                     id INT PRIMARY KEY CHECK(id=1), days INT NOT NULL,
                     cluster_size INT NOT NULL DEFAULT 4, similarity REAL NOT NULL DEFAULT 0.44,
                     perplexity INT NOT NULL DEFAULT 6)""")
        conn.execute(
            "ALTER TABLE runtime_settings ADD COLUMN IF NOT EXISTS important_services text[]"
        )
        conn.execute(
            "INSERT INTO runtime_settings(id,days) VALUES(1,%s) ON CONFLICT DO NOTHING",
            (DAYS,),
        )
        conn.execute("""CREATE TABLE IF NOT EXISTS dashboard_shares (
                     dashboard UUID REFERENCES dashboards(id) ON DELETE CASCADE,
                     member UUID REFERENCES accounts(id) ON DELETE CASCADE,
                     role TEXT NOT NULL CHECK(role IN ('viewer','editor')),
                     PRIMARY KEY(dashboard,member))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS ingest_sources (
            id UUID PRIMARY KEY, label TEXT NOT NULL, services TEXT[] NOT NULL,
            digest BYTEA UNIQUE, created TIMESTAMPTZ NOT NULL DEFAULT now(),
            revoked TIMESTAMPTZ)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS snapshots (
                     stamp BIGINT PRIMARY KEY, payload JSONB NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS history (
                     stamp BIGINT PRIMARY KEY, mode TEXT, settings JSONB)""")
    bus.setnx("generator:key", secrets.token_urlsafe(32))
    bus.setnx(
        "demo",
        json.dumps(
            {
                "mode": "cascade",
                "since": int(time.time()) - 60,
                "rate": 10,
                "paused": False,
            }
        ),
    )


def audit(conn, uid, action, target=""):
    conn.execute(
        """INSERT INTO audit(actor,action,target)
                    VALUES(COALESCE((SELECT username FROM accounts WHERE id=%s),'system'),%s,%s)""",
        (uid, action, str(target)[:256]),
    )


def settings(conn=None):
    if conn is None:
        with psycopg.connect(PG) as session:
            return settings(session)
    row = conn.execute(
        "SELECT days,cluster_size,round(similarity::numeric,2),perplexity,important_services FROM runtime_settings WHERE id=1"
    ).fetchone()
    return dict(
        days=row[0],
        cluster_size=row[1],
        similarity=float(row[2]),
        perplexity=row[3],
        important_services=row[4]
        if row[4] is not None
        else (
            []
            if os.getenv("LOGVISION_MODE") == "live"
            else ["auth", "database", "payment"]
        ),
    )


def save(snapshot, days=DAYS):
    payload = json.dumps(snapshot, ensure_ascii=False)
    with psycopg.connect(PG) as conn:
        conn.execute(
            "INSERT INTO snapshots VALUES (%s, %s)", (snapshot["stamp"], payload)
        )
        # Снимки за последние 20 минут и по одному за каждый час до конца срока хранения.
        conn.execute(
            """DELETE FROM snapshots WHERE stamp < %s OR
                    (stamp < %s AND stamp NOT IN (SELECT max(stamp) FROM snapshots GROUP BY stamp/3600000))""",
            (snapshot["stamp"] - days * 86400000, snapshot["stamp"] - 1200000),
        )
        conn.execute(
            "DELETE FROM history WHERE stamp < %s",
            (snapshot["stamp"] - days * 86400000,),
        )
    with bus.pipeline() as p:
        p.set("snapshot", payload).set("analysis:stamp", snapshot["stamp"]).delete(
            "error"
        ).publish(CHANNEL, snapshot["stamp"]).execute()


def snapshot(stamp=None):
    current = bus.get("snapshot")
    if current:
        data = json.loads(current)
        if stamp is None or stamp == data["stamp"]:
            return data
    with psycopg.connect(PG) as conn:
        row = (
            conn.execute(
                "SELECT payload FROM snapshots WHERE stamp=%s", (stamp,)
            ).fetchone()
            if stamp
            else (
                conn.execute(
                    "SELECT payload FROM snapshots ORDER BY stamp DESC LIMIT 1"
                ).fetchone()
            )
        )
        return row[0] if row else None
