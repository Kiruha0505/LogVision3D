"""Role management and operational controls for this installation."""

import time
from typing import Annotated, Literal
from uuid import UUID

import httpx
import psycopg
from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from . import storage as db
from .accounts import Admin

router = APIRouter(prefix="/admin", tags=["admin"])


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: Literal["developer", "admin", "observer"]
    blocked: bool


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    cluster_size: int = Field(ge=3, le=30)
    similarity: float = Field(ge=0, le=1, multiple_of=0.01)
    perplexity: int = Field(ge=2, le=50)
    days: int = Field(ge=1, le=365)
    important_services: (
        list[Annotated[str, Field(pattern=r"^[a-zA-Z0-9._-]{1,60}$")]] | None
    ) = Field(default=None, max_length=100)
    confirm_shorter: bool = False


@router.get("/users")
def users(user: Admin):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        return conn.execute("""SELECT a.id,a.username,a.role,a.blocked,a.pending,count(d.id) AS boards
           FROM accounts a LEFT JOIN dashboards d ON d.owner=a.id
           GROUP BY a.id ORDER BY username""").fetchall()


@router.put("/users/{uid}")
def update_user(uid: UUID, body: Change, user: Admin):
    if user == uid:
        raise HTTPException(409, "Нельзя менять собственную роль или блокировать себя")
    with psycopg.connect(db.PG) as conn:
        conn.execute("LOCK TABLE accounts IN SHARE ROW EXCLUSIVE MODE")
        if not conn.execute(
            "SELECT id FROM accounts WHERE id=%s AND role='admin' AND NOT blocked",
            (user,),
        ).fetchone():
            raise HTTPException(403, "Недостаточно прав")
        row = conn.execute(
            """UPDATE accounts SET role=%s,blocked=%s,epoch=epoch+1
            WHERE id=%s AND (NOT pending OR role=%s) RETURNING username""",
            (body.role, body.blocked, uid, body.role),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Пользователь не найден")
        conn.execute(
            "DELETE FROM access_codes WHERE subject=%s OR issuer=%s", (uid, uid)
        )
        if body.role != "admin":
            conn.execute(
                """UPDATE accounts SET home=NULL WHERE id=%s AND home IN
                 (SELECT d.id FROM dashboards d WHERE d.owner<>%s AND NOT EXISTS
                  (SELECT 1 FROM dashboard_shares s WHERE s.dashboard=d.id AND s.member=%s))""",
                (uid, uid, uid),
            )
        state = "заблокирован" if body.blocked else "активен"
        db.audit(conn, user, "Учётная запись", f"{row[0]} · {body.role} · {state}")
    return {"ok": True}


@router.get("/audit")
def audit(user: Admin, before: int | None = None):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        return conn.execute(
            """SELECT * FROM audit WHERE id < %s ORDER BY id DESC LIMIT 51""",
            (before if before is not None else 2**63 - 1,),
        ).fetchall()


@router.get("/settings")
def settings(user: Admin):
    return db.settings()


def ttl(table, days):
    db.query(f"ALTER TABLE {table} MODIFY TTL created + INTERVAL {days} DAY")


@router.put("/settings")
def configure(body: Options, user: Admin):
    with psycopg.connect(db.PG) as conn:
        conn.execute("SELECT id FROM runtime_settings WHERE id=1 FOR UPDATE")
        previous = db.settings(conn)
        if body.days < previous["days"] and not body.confirm_shorter:
            raise HTTPException(409, "Подтвердите сокращение срока хранения")
        if body.days != previous["days"]:
            try:
                ttl("logs", body.days)
                ttl("embeddings", body.days)
            except (RuntimeError, httpx.HTTPError):
                ttl("logs", previous["days"])
                raise HTTPException(503, "Не удалось обновить срок хранения")
        conn.execute(
            """UPDATE runtime_settings SET days=%s,cluster_size=%s,
                     similarity=%s,perplexity=%s,important_services=%s WHERE id=1""",
            (
                body.days,
                body.cluster_size,
                body.similarity,
                body.perplexity,
                previous["important_services"]
                if body.important_services is None
                else sorted({name.lower() for name in body.important_services}),
            ),
        )
        data = db.settings(conn)
        db.audit(
            conn,
            user,
            "Настройки обработки",
            ", ".join(f"{key}={value}" for key, value in data.items()),
        )
        return data


@router.get("/status")
def status(user: Admin):
    start = time.monotonic()
    with psycopg.connect(db.PG) as conn:
        pg = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        stamp = conn.execute("SELECT max(stamp) FROM snapshots").fetchone()[0]
    pending = db.bus.xrange(db.STREAM, count=1)
    result = {
        "writer": bool(db.bus.exists("writer:alive")),
        "writer_error": db.bus.get("writer:error"),
        "rejected": db.bus.xlen("writer:rejected"),
        "queue_age": max(0, int(time.time() - int(pending[0][0].split("-")[0]) / 1000))
        if pending
        else 0,
        "pg_bytes": pg,
        "pg_ms": round((time.monotonic() - start) * 1000, 1),
        "stamp": stamp,
        "queue": db.bus.xlen(db.STREAM),
        "error": db.bus.get("error"),
        "generator": bool(db.bus.exists("generator:alive")),
        "worker": bool(
            stamp and time.time() * 1000 - stamp < max(45000, db.REFRESH * 3000)
        ),
    }
    start = time.monotonic()
    result["redis_bytes"] = db.bus.info("memory")["used_memory"]
    result["redis_ms"] = round((time.monotonic() - start) * 1000, 1)
    start = time.monotonic()
    try:
        row = db.query("""SELECT sum(bytes_on_disk) AS bytes,sumIf(rows,table='logs') AS n
                       FROM system.parts WHERE active AND database=currentDatabase()
                       AND table IN ('logs','embeddings') FORMAT JSONEachRow""")[0]
        result.update(
            ch_bytes=int(row["bytes"]),
            rows=int(row["n"]),
            ch_ms=round((time.monotonic() - start) * 1000, 1),
        )
    except (RuntimeError, httpx.HTTPError):
        result["ch_bytes"] = None
    return result
