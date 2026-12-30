"""Shared dashboards for the local LogVision installation."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, HTTPException, Query
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from . import storage as db
from .accounts import Login, User, Writer
from .models import Level

router = APIRouter(prefix="/dashboards", tags=["dashboards"])
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Filters(Schema):
    service: list[Annotated[str, Field(max_length=60)]] = Field(max_length=100)
    level: list[Level] = Field(max_length=4)
    topic: list[Annotated[str, Field(max_length=256)]] = Field(max_length=100)


class Chart(Schema):
    group: Literal["topic", "service", "level"]
    minutes: Literal[15, 60, 360, 1440]
    metric: Literal["count", "rate", "share"]
    view: Literal["lines", "bars"]
    filters: Filters
    text: str = Field(max_length=120)


class Template(Schema):
    name: Name
    config: Chart


class Library(Schema):
    revision: int = Field(ge=0, le=2**53 - 1)
    items: list[Template] = Field(max_length=30)


@router.get("/templates/me")
def templates(user: Writer):
    with psycopg.connect(db.PG) as conn:
        row = conn.execute(
            "SELECT revision,items FROM chart_templates WHERE owner=%s", (user,)
        ).fetchone()
        return (
            dict(revision=row[0], items=row[1]) if row else dict(revision=0, items=[])
        )


@router.post("/templates/me")
def save_templates(body: Library, user: Writer):
    if len(set(t.name for t in body.items)) != len(body.items):
        raise HTTPException(422, "Duplicate template name")
    items = body.model_dump()["items"]
    with psycopg.connect(db.PG) as conn:
        if body.revision == 0:
            row = conn.execute(
                """INSERT INTO chart_templates VALUES (%s,1,%s)
                   ON CONFLICT DO NOTHING RETURNING revision""",
                (user, Jsonb(items)),
            ).fetchone()
        else:
            row = conn.execute(
                """UPDATE chart_templates SET items=%s, revision=revision+1
                   WHERE owner=%s AND revision=%s RETURNING revision""",
                (Jsonb(items), user, body.revision),
            ).fetchone()
        if not row:
            raise HTTPException(409, "Refresh templates")
        return dict(revision=row[0], items=items)


class Panel(Schema):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    title: Name
    config: Chart
    x: int = Field(ge=0, le=8)
    y: int = Field(ge=0, le=300)
    w: int = Field(ge=4, le=12)
    h: int = Field(ge=3, le=10)


class Dashboard(Schema):
    name: Name
    panels: list[Panel] = Field(max_length=20)

    @model_validator(mode="after")
    def valid_grid(self):
        for i, p in enumerate(self.panels):
            if p.x + p.w > 12:
                raise ValueError("Panel exceeds grid width")
            for q in self.panels[:i]:
                if p.id == q.id or (
                    p.x < q.x + q.w
                    and q.x < p.x + p.w
                    and p.y < q.y + q.h
                    and q.y < p.y + p.h
                ):
                    raise ValueError("Duplicate or overlapping panels")
        return self


ACCESS = """
SELECT d.id,d.name,d.revision,d.updated,a.username AS author,
       CASE WHEN me.role='observer' THEN 'viewer'
            WHEN d.owner=%(user)s THEN 'owner'
            WHEN me.role='admin' THEN 'manager'
            WHEN d.owner IS NULL THEN 'legacy' ELSE s.role END AS role
       {extra}
FROM dashboards d
JOIN accounts me ON me.id=%(user)s AND NOT me.blocked
LEFT JOIN accounts a ON a.id=d.owner
LEFT JOIN dashboard_shares s ON s.dashboard=d.id AND s.member=%(user)s
WHERE (me.role='admin' OR d.owner=%(user)s OR d.owner IS NULL OR s.member IS NOT NULL)
"""


def lookup(conn, uid, user, lock=False):
    row = conn.execute(
        ACCESS.format(extra=",d.panels")
        + " AND d.id=%(id)s"
        + (" FOR UPDATE OF d" if lock else ""),
        {"user": user, "id": uid},
    ).fetchone()
    if not row:
        raise HTTPException(404, "Дашборд недоступен")
    return row


def authorize(conn, uid, user, edit=False):
    # Serialize permission changes, preference writes and content edits.
    if not conn.execute(
        "SELECT id FROM dashboards WHERE id=%s FOR UPDATE", (uid,)
    ).fetchone():
        raise HTTPException(404, "Дашборд недоступен")
    row = lookup(conn, uid, user)
    if row["role"] not in ("owner", "manager") and not (
        edit and row["role"] == "editor"
    ):
        raise HTTPException(403, "Недостаточно прав")
    return row


@router.get("")
def list_dashboards(user: User):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        return conn.execute(
            ACCESS.format(extra="")
            + " ORDER BY (d.owner=%(user)s) DESC NULLS LAST, d.updated DESC",
            {"user": user},
        ).fetchall()


class Preference(BaseModel):
    home: UUID | None


@router.put("/home")
def set_home(user: User, body: Preference):
    uid = body.home
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        if uid:
            conn.execute("SELECT id FROM dashboards WHERE id=%s FOR UPDATE", (uid,))
            lookup(conn, uid, user)
        conn.execute("UPDATE accounts SET home=%s WHERE id=%s", (uid, user))
        db.audit(conn, user, "Стартовый дашборд", uid or "Карта")
    return body


@router.get("/{uid}")
def get_dashboard(uid: UUID, user: User):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        return lookup(conn, uid, user)


@router.post("", status_code=201)
def create_dashboard(body: Dashboard, user: Writer):
    uid = uuid4()
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO dashboards (id, name, panels, owner) VALUES (%s,%s,%s,%s)",
            (uid, body.name, Jsonb(body.model_dump()["panels"]), user),
        )
        db.audit(conn, user, "Создание дашборда", body.name)
        return lookup(conn, uid, user)


def checked(row, revision):
    if row["revision"] != revision:
        raise HTTPException(
            409, "Дашборд изменён. Сохраните копию или загрузите заново."
        )


@router.put("/{uid}")
def update_dashboard(
    uid: UUID, body: Dashboard, user: User, revision: int = Query(ge=1)
):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        checked(authorize(conn, uid, user, edit=True), revision)
        conn.execute(
            """UPDATE dashboards SET name=%s, panels=%s, revision=revision+1, updated=now()
               WHERE id=%s""",
            (body.name, Jsonb(body.model_dump()["panels"]), uid),
        )
        db.audit(conn, user, "Изменение дашборда", body.name)
        return lookup(conn, uid, user)


@router.delete("/{uid}")
def delete_dashboard(uid: UUID, user: User, revision: int = Query(ge=1)):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        row = authorize(conn, uid, user)
        checked(row, revision)
        db.audit(conn, user, "Удаление дашборда", row["name"])
        conn.execute("DELETE FROM dashboards WHERE id=%s", (uid,))
        return {"id": uid}


class Grant(Schema):
    username: Login
    role: Literal["viewer", "editor", "revoke"]


def members(conn, uid):
    return conn.execute(
        """SELECT a.username,s.role FROM dashboard_shares s JOIN accounts a ON s.member=a.id
           WHERE s.dashboard=%s ORDER BY a.username""",
        (uid,),
    ).fetchall()


@router.get("/{uid}/shares")
def list_shares(uid: UUID, user: User):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        authorize(conn, uid, user)
        return members(conn, uid)


@router.put("/{uid}/shares")
def share(uid: UUID, user: User, body: Grant):
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        board = authorize(conn, uid, user)
        if not board["author"]:
            raise HTTPException(422, "Общий дашборд уже доступен всем")
        target = conn.execute(
            "SELECT id FROM accounts WHERE username=%s AND NOT pending AND NOT blocked",
            (body.username.lower(),),
        ).fetchone()
        if not target:
            raise HTTPException(
                404, "Логин не найден. Коллеге нужно зарегистрироваться."
            )
        member = target["id"]
        if board["author"] == body.username.lower():
            raise HTTPException(422, "Пользователь уже владелец")
        db.audit(
            conn,
            user,
            "Права на дашборд",
            f"{board['name']} · {body.username} · {body.role}",
        )
        if body.role == "revoke":
            conn.execute(
                "DELETE FROM dashboard_shares WHERE dashboard=%s AND member=%s",
                (uid, member),
            )
            conn.execute(
                "UPDATE accounts SET home=NULL WHERE id=%s AND home=%s", (member, uid)
            )
        else:
            conn.execute(
                """INSERT INTO dashboard_shares VALUES (%s,%s,%s)
                            ON CONFLICT (dashboard,member) DO UPDATE SET role=EXCLUDED.role""",
                (uid, member, body.role),
            )
        return members(conn, uid)
