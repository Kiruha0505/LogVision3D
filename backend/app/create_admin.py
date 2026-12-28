"""Local Docker console only. Never pass passwords via command line arguments."""

import secrets
from getpass import getpass
from uuid import uuid4

import psycopg
from pydantic import ValidationError

from . import storage as db
from .accounts import Credentials, derive


def provision(credentials, role="admin"):
    name = credentials.username.lower()
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            "SELECT id,salt,digest,blocked FROM accounts WHERE username=%s FOR UPDATE",
            (name,),
        ).fetchone()
        if row:
            if role != "admin":
                raise ValueError("Логин занят")
            uid, salt, digest, blocked = row
            if blocked or not secrets.compare_digest(
                derive(credentials.password, salt), digest
            ):
                raise ValueError("Аккаунт заблокирован или пароль неверен")
            conn.execute(
                "UPDATE accounts SET role='admin',epoch=epoch+1 WHERE id=%s", (uid,)
            )
        else:
            uid = uuid4()
            salt = secrets.token_bytes(16)
            conn.execute(
                """INSERT INTO accounts(id,username,salt,digest,role)
                            VALUES (%s,%s,%s,%s,%s)""",
                (uid, name, salt, derive(credentials.password, salt), role),
            )
        db.audit(conn, uid, "Создание или назначение роли", role)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--role", choices=["developer", "admin", "observer"], default="admin"
    )
    role = parser.parse_args().role
    print("Роль пользователя:", role)
    username = input("Логин: ").strip()
    password = getpass("Пароль (10–128 символов): ")
    if password != getpass("Повторите пароль: "):
        raise SystemExit("Пароли не совпадают")
    try:
        provision(Credentials(username=username, password=password), role)
    except ValidationError:
        raise SystemExit(
            "Логин 3–32 символа (латиница, цифры, точка, дефис, подчёркивание), пароль 10–128 символов"
        )
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("Готово. Войдите в LogVision заново под логином", username.lower())
