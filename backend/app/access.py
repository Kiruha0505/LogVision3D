"""One-time owner bootstrap, employee onboarding and assisted recovery in Live."""

import hashlib
import os
import secrets
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from . import accounts as auth
from . import storage as db

router = APIRouter(dependencies=[Depends(auth.check_request)])
LOCK = "LOCK TABLE accounts IN SHARE ROW EXCLUSIVE MODE"
INVALID = "Код неверен, отозван или истёк. Проверьте логин и тип операции."
ACTION = {
    "setup": "Настройка",
    "invite": "Приглашение",
    "activate": "Активация",
    "reset": "Сброс пароля",
}


class Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["activate", "invite", "reset"]
    username: auth.Login
    role: Literal["developer", "observer"] = "observer"
    confirmation: SecretStr = Field(min_length=10, max_length=128)


class Redeem(auth.Credentials):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["setup", "join", "reset"]
    code: SecretStr = Field(min_length=43, max_length=43)


def fingerprint(value):
    return hashlib.sha256(value.encode()).digest()


def seed():
    digest = os.getenv("FIRST_ADMIN_SHA256")
    if not digest:
        return
    with psycopg.connect(db.PG) as conn:
        conn.execute(LOCK)
        conn.execute(
            """INSERT INTO access_codes(id,digest,kind,username,role,expires)
            SELECT %s,%s,'setup','','admin',to_timestamp(%s)
            WHERE NOT EXISTS (SELECT 1 FROM accounts)
            ON CONFLICT DO NOTHING""",
            (uuid4(), bytes.fromhex(digest), int(os.environ["FIRST_ADMIN_UNTIL"])),
        )


@router.get("/auth/setup")
def status():
    with psycopg.connect(db.PG) as conn:
        return {
            "first": conn.execute(
                "SELECT NOT EXISTS(SELECT 1 FROM accounts)"
            ).fetchone()[0]
        }


def generate(conn, kind, name, role, issuer=None, subject=None):
    token = secrets.token_urlsafe(32)
    seconds = {"setup": 86400, "invite": 86400, "activate": 86400, "reset": 900}[kind]
    conn.execute(
        "DELETE FROM access_codes WHERE username=%s OR expires<=now() AND kind<>'setup'",
        (name,),
    )
    row = conn.execute(
        """INSERT INTO access_codes
       (id,digest,kind,username,role,issuer,issuer_epoch,subject,subject_epoch,expires)
       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,now()+make_interval(secs=>%s)) RETURNING id,expires""",
        (
            uuid4(),
            fingerprint(token),
            kind,
            name,
            role,
            issuer["id"] if issuer else None,
            issuer["epoch"] if issuer else None,
            subject["id"] if subject else None,
            subject["epoch"] if subject else None,
            seconds,
        ),
    ).fetchone()
    db.audit(
        conn, issuer["id"] if issuer else None, "Выдан код", ACTION[kind] + " · " + name
    )
    return dict(row, code=token, username=name, kind=kind)


def account(conn, name):
    return conn.execute(
        "SELECT id,role,blocked,epoch,pending FROM accounts WHERE username=%s", (name,)
    ).fetchone()


@router.post("/admin/access", status_code=201)
def issue(body: Issue, user: auth.Admin, response: Response):
    response.headers["Cache-Control"] = "no-store"
    name = body.username.lower()
    auth.limit("confirm:" + str(user))
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        actor = conn.execute(
            "SELECT id,epoch,salt,digest FROM accounts WHERE id=%s AND role='admin' AND NOT blocked AND NOT pending",
            (user,),
        ).fetchone()
        if not actor or not secrets.compare_digest(
            auth.derive(body.confirmation, actor["salt"]), actor["digest"]
        ):
            raise HTTPException(403, "Проверьте пароль администратора")
        db.bus.delete("auth-attempt:confirm:" + str(user))
        conn.execute(LOCK)
        if not conn.execute(
            "SELECT 1 FROM accounts WHERE id=%s AND epoch=%s AND NOT blocked AND role='admin'",
            (user, actor["epoch"]),
        ).fetchone():
            raise HTTPException(403, "Сеанс устарел")
        target = account(conn, name)
        if target and (target["blocked"] or target["role"] == "admin"):
            raise HTTPException(409, "Нельзя выдать код этому пользователю")
        if body.kind == "reset":
            if not target or target["pending"]:
                raise HTTPException(409, "Выберите активного сотрудника")
        elif target and (body.kind != "activate" or not target["pending"]):
            raise HTTPException(409, "Логин занят")
        elif body.kind == "activate" and not target:
            conn.execute(
                """INSERT INTO accounts(id,username,role,salt,digest,pending)
                    VALUES(%s,%s,%s,%s,%s,true)""",
                (
                    uuid4(),
                    name,
                    body.role,
                    secrets.token_bytes(16),
                    secrets.token_bytes(32),
                ),
            )
            target = account(conn, name)
            db.audit(conn, user, "Создан сотрудник", name + " · " + body.role)
        return generate(
            conn,
            body.kind,
            name,
            target["role"] if target else body.role,
            actor,
            target,
        )


@router.get("/admin/access")
def active(user: auth.Admin):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        return conn.execute("""SELECT id,kind,username,role,expires FROM access_codes
            WHERE expires>now() AND kind<>'setup' AND issuer IS NOT NULL ORDER BY expires""").fetchall()


@router.delete("/admin/access/{key}")
def revoke(key: UUID, user: auth.Admin):
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            "DELETE FROM access_codes WHERE id=%s AND issuer IS NOT NULL RETURNING username",
            (key,),
        ).fetchone()
        if row:
            db.audit(conn, user, "Отозван код", row[0])
    return {"ok": True}


@router.post("/auth/redeem")
def redeem(body: Redeem, request: Request, response: Response):
    name = body.username.lower()
    purpose = body.kind
    digest = fingerprint(body.code.get_secret_value())
    if len(body.password.get_secret_value().strip()) < 15:
        raise HTTPException(422, "Введите пароль от 15 до 128 символов без пробелов по краям")
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        if not conn.execute(
            "SELECT 1 FROM access_codes WHERE digest=%s AND expires>now()", (digest,)
        ).fetchone():
            raise HTTPException(400, INVALID)
        salt = secrets.token_bytes(16)
        password = auth.derive(body.password, salt)
        conn.execute(LOCK)
        grant = conn.execute(
            """DELETE FROM access_codes WHERE digest=%s AND expires>clock_timestamp() RETURNING *""",
            (digest,),
        ).fetchone()
        # A failed check rolls back the deletion. Concurrent claims serialize here.
        if (
            not grant
            or purpose
            != {
                "invite": "join",
                "activate": "join",
                "setup": "setup",
                "reset": "reset",
            }[grant["kind"]]
        ):
            raise HTTPException(400, INVALID)
        if purpose != "setup" and grant["username"] != name:
            raise HTTPException(400, INVALID)
        if (
            grant["issuer"]
            and not conn.execute(
                """SELECT 1 FROM accounts WHERE id=%s AND epoch=%s
                AND role='admin' AND NOT blocked AND NOT pending""",
                (grant["issuer"], grant["issuer_epoch"]),
            ).fetchone()
        ):
            raise HTTPException(400, INVALID)
        if (
            purpose == "setup"
            and conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
        ):
            raise HTTPException(409, INVALID)
        if grant["subject"]:
            row = conn.execute(
                """UPDATE accounts SET pending=false,salt=%s,digest=%s,epoch=epoch+1
                 WHERE id=%s AND username=%s AND epoch=%s AND pending=%s AND NOT blocked
                 RETURNING id,epoch""",
                (
                    salt,
                    password,
                    grant["subject"],
                    name,
                    grant["subject_epoch"],
                    purpose == "join",
                ),
            ).fetchone()
        else:
            row = conn.execute(
                """INSERT INTO accounts(id,username,salt,digest,role) VALUES(%s,%s,%s,%s,%s)
                  ON CONFLICT DO NOTHING RETURNING id,epoch""",
                (uuid4(), name, salt, password, grant["role"]),
            ).fetchone()
        if not row:
            raise HTTPException(400, INVALID)
        db.audit(conn, row["id"], ACTION[grant["kind"]], grant["role"])
        if purpose == "reset":
            conn.execute("DELETE FROM access_codes WHERE issuer=%s", (row["id"],))
    if purpose == "reset":
        db.bus.delete("auth-attempt:login:" + name)
        return {"ok": True}
    return auth.start(row["id"], request, response, row["epoch"])
