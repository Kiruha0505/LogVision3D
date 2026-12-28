import hashlib
import secrets
import os
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from . import storage as db

COOKIE = "lv_session"
TTL = 7 * 86400
Login = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{3,32}$")]


class Credentials(BaseModel):
    username: Login
    password: SecretStr = Field(min_length=10, max_length=128)


def session_key(token: str):
    return "session:" + hashlib.sha256(token.encode()).hexdigest()


def check_request(request: Request):
    if request.method != "GET" and request.headers.get("x-logvision") != "1":
        raise HTTPException(403, "Требуется заголовок X-LogVision")


router = APIRouter(prefix="/auth", dependencies=[Depends(check_request)])


def resolve_session(value):
    if not value:
        return None
    raw, _, epoch = value.partition(":")
    uid = UUID(raw)
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            "SELECT role,epoch FROM accounts WHERE id=%s AND NOT blocked AND NOT pending", (uid,)
        ).fetchone()
    if row and str(row[1]) == (epoch or "0"):
        return uid, row[0]


def current(request: Request):
    check_request(request)
    session = resolve_session(db.bus.get(session_key(request.cookies.get(COOKIE, ""))))
    if not session or request.headers.get("x-account", str(session[0])) != str(
        session[0]
    ):
        raise HTTPException(401, "Войдите в аккаунт")
    request.state.role = session[1]
    return session[0]


User = Annotated[UUID, Depends(current)]


def admin(request: Request, user: User):
    if request.state.role != "admin":
        raise HTTPException(403, "Требуется роль администратора")
    return user


Admin = Annotated[UUID, Depends(admin)]


def writer(request: Request, user: User):
    if request.state.role == "observer":
        raise HTTPException(403, "Наблюдателю доступен только просмотр")
    return user


Writer = Annotated[UUID, Depends(writer)]


def profile(uid):
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            "SELECT username, home, role FROM accounts WHERE id=%s AND NOT blocked",
            (uid,),
        ).fetchone()
        if not row:
            raise HTTPException(401, "Войдите в аккаунт")
        return dict(id=uid, username=row[0], home=row[1], role=row[2])


@router.get("/me")
def me(user: User):
    return profile(user)


def derive(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.get_secret_value().encode(), salt, 600000
    )


def limit(name):
    key = "auth-attempt:" + name
    count, _ = db.bus.pipeline().incr(key).expire(key, 300, nx=True).execute()
    if count > 10:
        raise HTTPException(429, "Слишком много попыток. Повторите через пять минут.")


def start(uid, request, response, epoch=0):
    old = request.cookies.get(COOKIE)
    if old:
        db.bus.delete(session_key(old))
    token = secrets.token_urlsafe(32)
    db.bus.set(session_key(token), f"{uid}:{epoch}", ex=TTL)
    response.set_cookie(
        COOKIE,
        token,
        max_age=TTL,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https" or os.getenv("SECURE_COOKIE")=="1",
    )
    return profile(uid)


@router.post("/register", status_code=201)
def register(body: Credentials, request: Request, response: Response):
    from .ingress import LIVE
    if LIVE:
        raise HTTPException(403, "Регистрация отключена")
    name = body.username.lower()
    limit("register:" + name)
    uid, salt = uuid4(), secrets.token_bytes(16)
    digest = derive(body.password, salt)
    with psycopg.connect(db.PG) as conn:
        if not conn.execute(
            """INSERT INTO accounts (id, username, salt, digest) VALUES (%s,%s,%s,%s)
               ON CONFLICT (username) DO NOTHING RETURNING id""",
            (uid, name, salt, digest),
        ).fetchone():
            raise HTTPException(409, "Логин занят")
        db.audit(conn, uid, "Регистрация")
    return start(uid, request, response)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    name = body.username.lower()
    limit("login:" + name)
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            "SELECT id, salt, digest, blocked, epoch FROM accounts WHERE username=%s AND NOT pending",
            (name,),
        ).fetchone()
    digest = derive(body.password, row[1] if row else bytes(16))
    if not row or not secrets.compare_digest(row[2], digest):
        raise HTTPException(401, "Неверный логин или пароль")
    if row[3]:
        raise HTTPException(403, "Учётная запись заблокирована")
    with psycopg.connect(db.PG) as conn:
        db.audit(conn, row[0], "Вход")
    db.bus.delete("auth-attempt:login:" + name)
    return start(row[0], request, response, row[4])


@router.post("/logout")
def logout(request: Request, response: Response):
    session = resolve_session(
        db.bus.getdel(session_key(request.cookies.get(COOKIE, "")))
    )
    if session:
        with psycopg.connect(db.PG) as conn:
            db.audit(conn, session[0], "Выход")
    response.delete_cookie(COOKIE)
    return {"ok": True}
