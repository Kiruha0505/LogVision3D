"""Team investigation records survive snapshot expiry without retaining raw logs."""

from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, HTTPException, Query
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import Field

from . import storage as db
from .accounts import User, Writer
from .dashboards import Schema
from .models import Mode, scrub
from .summary import summarize

router = APIRouter(prefix="/incidents", tags=["incidents"])


class Source(Schema):
    stamp: int = Field(ge=1, le=253402300799999)
    mode: Mode
    minutes: int = Field(ge=1, le=60)
    service: str = Field(max_length=60)
    level: Literal["", "WARN", "ERROR", "CRITICAL"]
    gid: str = Field(min_length=1, max_length=128)


class Action(Schema):
    revision: int = Field(ge=1)
    action: Literal["take", "release", "save", "resolve", "reopen"]
    note: str = Field(default="", max_length=1000)


@router.get("")
def list_incidents(user: User, offset: int = Query(0, ge=0, le=1000000)):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        return conn.execute(
            """SELECT i.*,a.username AS responsible FROM incidents i
               LEFT JOIN accounts a ON a.id=i.assignee
               ORDER BY i.resolved,i.updated DESC,i.id LIMIT 21 OFFSET %s""",
            (offset,),
        ).fetchall()


@router.post("")
def create(source: Source, user: Writer):
    data = db.snapshot(source.stamp)
    if not data:
        raise HTTPException(404, "Снимок недоступен")
    view = summarize(data, source.mode, source.minutes, source.service, source.level)
    cluster = next((c for c in view["clusters"] if c["id"] == source.gid), None)
    if not cluster:
        raise HTTPException(404, "Кластер недоступен")
    summary = {k: cluster[k] for k in ("title", "count", "priority", "services")}
    ref = Jsonb(source.model_dump())
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            """INSERT INTO incidents(id,source,summary) VALUES (%s,%s,%s)
               ON CONFLICT(source) DO NOTHING RETURNING id""",
            (uuid4(), ref, Jsonb(summary)),
        ).fetchone()
        if row:
            db.audit(conn, user, "Создание инцидента", row[0])
        else:
            row = conn.execute(
                "SELECT id FROM incidents WHERE source=%s", (ref,)
            ).fetchone()
        return {"id": row[0]}


@router.post("/{uid}")
def update(uid: UUID, body: Action, user: Writer):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE id=%s FOR UPDATE", (uid,)
        ).fetchone()
        if not row:
            raise HTTPException(404)
        if body.revision != row["revision"]:
            raise HTTPException(409)
        owner, done, note = row["assignee"], row["resolved"], row["note"]
        action = body.action
        if done:
            if action != "reopen":
                raise HTTPException(409)
            owner, done = user, False
        elif action == "take" and not owner:
            owner = user
        elif action == "release":
            if owner != user:
                role = conn.execute(
                    "SELECT role FROM accounts WHERE id=%s", (user,)
                ).fetchone()
                if role["role"] != "admin":
                    raise HTTPException(403)
            owner = None
        elif action in ("resolve", "save"):
            if owner != user:
                raise HTTPException(403)
            note = scrub(body.note.strip())
            done = action == "resolve"
            if done and not note:
                raise HTTPException(422, "Опишите результат")
        else:
            raise HTTPException(409)
        conn.execute(
            """UPDATE incidents SET assignee=%s,resolved=%s,note=%s,
               revision=revision+1,updated=now() WHERE id=%s""",
            (owner, done, note, uid),
        )
        db.audit(conn, user, "Инцидент · " + action, uid)
        return {"revision": body.revision + 1}
