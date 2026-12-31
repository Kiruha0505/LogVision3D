"""Live write-only credentials scoped to an explicit list of services."""

import hashlib
import secrets
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, HTTPException, Response
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from . import accounts, storage as db

router = APIRouter(prefix="/admin/sources")


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(
        min_length=1,
        max_length=60,
        pattern=r"^[a-zA-Zа-яА-ЯёЁ0-9._-][a-zA-Zа-яА-ЯёЁ0-9._ -]*$",
    )
    services: list[Annotated[str, Field(pattern=r"^[a-zA-Z0-9._-]{1,60}$")]] = Field(
        min_length=1, max_length=100
    )
    confirmation: SecretStr = Field(min_length=10, max_length=128)


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def lookup(token):
    if token.startswith("lvsrc_") and len(token) == 49:
        with psycopg.connect(db.PG) as conn:
            row = conn.execute(
                "SELECT id,services FROM ingest_sources WHERE digest=%s AND revoked IS NULL",
                (digest(token),),
            ).fetchone()
        if row:
            return str(row[0]), frozenset(row[1])
    raise HTTPException(401, "Invalid source token")


@router.get("")
def sources(user: accounts.Admin):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        result = conn.execute(
            "SELECT id,label,services,created,revoked FROM ingest_sources ORDER BY created DESC"
        ).fetchall()
    if result:
        stamps = db.bus.mget(["source:last:" + str(row["id"]) for row in result])
        for row, stamp in zip(result, stamps):
            row["last"] = int(stamp) if stamp else None
    return result


@router.post("", status_code=201)
def issue(body: Source, response: Response, user: accounts.Admin):
    accounts.limit("confirm:" + str(user))
    response.headers["Cache-Control"] = "no-store"
    with psycopg.connect(db.PG) as conn:
        actor = conn.execute(
            "SELECT salt,digest FROM accounts WHERE id=%s AND role='admin' AND NOT blocked AND NOT pending FOR SHARE",
            (user,),
        ).fetchone()
        if not actor or not secrets.compare_digest(
            accounts.derive(body.confirmation, actor[0]), actor[1]
        ):
            raise HTTPException(403, "Проверьте пароль администратора")
        db.bus.delete("auth-attempt:confirm:" + str(user))
        uid, token = uuid4(), "lvsrc_" + secrets.token_urlsafe(32)
        services = sorted({name.lower() for name in body.services})
        conn.execute(
            "INSERT INTO ingest_sources(id,label,services,digest) VALUES (%s,%s,%s,%s)",
            (uid, body.label, services, digest(token)),
        )
        db.audit(conn, user, "Ключ источника создан", f"{body.label} · {uid}")
    return {"id": uid, "token": token}


@router.delete("/{uid}")
def revoke(uid: UUID, user: accounts.Admin):
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            "UPDATE ingest_sources SET digest=NULL,revoked=now() WHERE id=%s AND revoked IS NULL RETURNING label",
            (uid,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Активный источник не найден")
        db.audit(conn, user, "Ключ источника отозван", f"{row[0]} · {uid}")
    return {"ok": True}
