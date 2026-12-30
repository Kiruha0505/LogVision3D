"""Exercise Live account flows in a disposable PostgreSQL schema on the test stack."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from app import access, accounts, admin, dashboards, incidents, ingress, owner, sources
from app import storage as db
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(
    not os.getenv("LIVE_URL") or ingress.LIVE,
    reason="Requires isolated demo test stack",
)
headers = {"X-LogVision": "1"}
password = secrets.token_urlsafe(24)


@pytest.fixture()
def clients(monkeypatch):
    namespace = "onboarding_" + uuid4().hex
    with psycopg.connect(db.PG, autocommit=True) as conn:
        ident = psycopg.sql.Identifier(namespace)
        conn.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(ident))
        try:
            monkeypatch.setattr(
                db,
                "PG",
                psycopg.conninfo.make_conninfo(
                    db.PG, options="-c search_path=" + namespace
                ),
            )
            monkeypatch.setattr(db, "query", lambda *a, **kw: None)
            monkeypatch.setattr(ingress, "LIVE", True)
            db.setup()
            app = FastAPI()
            for router in (
                access.router,
                accounts.router,
                admin.router,
                sources.router,
                dashboards.router,
                incidents.router,
            ):
                app.include_router(router)
            yield [TestClient(app, headers=headers) for _ in range(3)]
        finally:
            conn.execute(psycopg.sql.SQL("DROP SCHEMA {} CASCADE").format(ident))


def claim(client, code, kind="join", name="employee", pw=password, **extra):
    return client.post(
        "/auth/redeem",
        json=dict(username=name, password=pw, kind=kind, code=code, **extra),
    )


def issue(
    client, kind="invite", name="employee", role="developer", confirmation=password
):
    return client.post(
        "/admin/access",
        json={
            "username": name,
            "kind": kind,
            "role": role,
            "confirmation": confirmation,
        },
    )


def setup(client):
    code = owner.issue()
    assert claim(client, code, "setup", "owner").json()["role"] == "admin"


def test_first_admin(clients, monkeypatch):
    a, b, c = clients
    assert a.get("/auth/setup").json()["first"]
    assert (
        a.post(
            "/auth/register", json={"username": "owner", "password": password}
        ).status_code
        == 403
    )
    original = secrets.token_urlsafe(32)
    monkeypatch.setenv("FIRST_ADMIN_SHA256", access.fingerprint(original).hex())
    monkeypatch.setenv("FIRST_ADMIN_UNTIL", "2147483647")
    access.seed()
    code = owner.issue()
    access.seed()
    assert claim(a, original, "setup", "owner").status_code == 400
    assert claim(a, code, "setup", "owner", "tiny").status_code == 422
    assert claim(a, code, "setup", "owner", " " * 16).status_code == 422
    assert (
        TestClient(a.app)
        .post(
            "/auth/redeem",
            json={
                "code": code,
                "kind": "setup",
                "username": "owner",
                "password": password,
            },
        )
        .status_code
        == 403
    )
    with ThreadPoolExecutor(2) as pool:
        result = list(
            pool.map(
                lambda client: claim(client, code, "setup", "owner").status_code, [a, b]
            )
        )
    assert sorted(result) == [200, 400]
    assert not c.get("/auth/setup").json()["first"]
    assert c.get("/admin/access").status_code == 401
    with pytest.raises(SystemExit):
        owner.issue()


def test_invitation_scope_and_revocation(clients):
    a, b, c = clients
    setup(a)
    assert issue(a, role="admin").status_code == 422
    assert issue(a, confirmation="not-the-password").status_code == 403
    g = issue(a).raise_for_status().json()
    assert g["code"] not in a.get("/admin/access").text
    assert g["code"] not in a.get("/admin/audit").text
    assert a.delete("/admin/access/" + g["id"]).is_success
    assert claim(b, g["code"]).status_code == 400
    code = issue(a).json()["code"]
    assert claim(b, code, name="someone").status_code == 400
    assert claim(b, code, "reset").status_code == 400
    assert claim(b, code, role="admin").status_code == 422
    assert claim(b, code).json()["role"] == "developer"
    assert claim(c, code).status_code == 400
    assert issue(b).status_code == 403
    assert issue(a, "reset", "owner").status_code == 409


def test_activation_and_password_reset(clients):
    a, b, c = clients
    setup(a)
    first = issue(a, "activate", role="observer").json()["code"]
    assert any(r["pending"] for r in a.get("/admin/users").json())
    assert issue(a, "reset").status_code == 409
    second = issue(a, "activate").json()["code"]
    assert claim(b, first).status_code == 400
    assert claim(b, second).json()["role"] == "observer"
    assert issue(b).status_code == 403
    code = issue(a, "reset").json()["code"]
    changed = secrets.token_urlsafe(24)
    assert claim(c, code, "reset", pw=changed).json() == {"ok": True}
    assert b.get("/auth/me").status_code == 401
    assert c.get("/auth/me").status_code == 401
    assert claim(c, code, "reset").status_code == 400
    assert (
        b.post(
            "/auth/login", json={"username": "employee", "password": password}
        ).status_code
        == 401
    )
    assert (
        b.post(
            "/auth/login", json={"username": "employee", "password": changed}
        ).status_code
        == 200
    )


def test_expiry_block_and_owner_recovery(clients):
    a, b, c = clients
    setup(a)
    old = issue(a).json()["code"]
    with psycopg.connect(db.PG) as conn:
        conn.execute("UPDATE access_codes SET expires=now()-interval '1 second'")
    assert claim(b, old).status_code == 400
    uid = claim(b, issue(a).json()["code"]).json()["id"]
    reset = issue(a, "reset").json()["code"]
    assert a.put(
        "/admin/users/" + uid, json={"role": "developer", "blocked": True}
    ).is_success
    assert issue(a, "reset").status_code == 409
    assert claim(c, reset, "reset").status_code == 400
    invite = issue(a, name="friend").json()["code"]
    assert claim(
        c, owner.issue("owner"), "reset", "owner", secrets.token_urlsafe(24)
    ).is_success
    assert a.get("/auth/me").status_code == 401
    assert claim(b, invite, name="friend").status_code == 400


def test_scoped_sources(clients, monkeypatch):
    from app.main import enqueue
    from fastapi import HTTPException

    admin, other, _ = clients
    setup(admin)
    path = "/admin/sources"
    assert other.get(path).status_code == 401
    body = dict(label="lab", services=["Mail"], confirmation=password)
    assert (
        admin.post(path, json={**body, "confirmation": "invalid-password"}).status_code
        == 403
    )
    result = admin.post(path, json=body)
    assert result.status_code == 201
    token = result.json()["token"]
    source = sources.lookup(token)
    assert source[1] == {"mail"}
    assert token not in admin.get(path).text
    with pytest.raises(HTTPException) as exc:
        enqueue([{"service": "api", "id": "x"}], source)
    assert exc.value.status_code == 403
    monkeypatch.setattr(db, "STREAM", "qa:" + str(uuid4()))
    try:
        row = {"service": "mail", "id": "1"}
        first = enqueue([row], source, "unique", b"batch")
        assert enqueue([{**row, "id": "2"}], source, "unique", b"batch") == first
        assert db.bus.xlen(db.STREAM) == 1
        with pytest.raises(HTTPException) as err:
            enqueue([row], source, "unique", b"different")
        assert err.value.status_code == 409
        assert admin.get(path).json()[0]["last"]
        assert admin.delete(path + "/" + source[0]).status_code == 200
        with pytest.raises(HTTPException) as revoked:
            sources.lookup(token)
        assert revoked.value.status_code == 401
    finally:
        db.bus.delete(db.STREAM, "source:last:" + source[0])


def test_personal_templates(clients):
    a, b, c = clients
    setup(a)
    claim(b, issue(a).json()["code"]).raise_for_status()
    claim(
        c, issue(a, name="viewer", role="observer").json()["code"], name="viewer"
    ).raise_for_status()
    path = "/dashboards/templates/me"
    empty = {"revision": 0, "items": []}
    assert b.get(path).json() == empty
    config = dict(
        group="topic",
        minutes=60,
        metric="count",
        view="lines",
        filters=dict(service=[], topic=[], level=["ERROR"]),
        text="demo",
    )
    body = dict(revision=0, items=[dict(name="mine", config=config)])
    saved = b.post(path, json=body).raise_for_status().json()
    assert saved == b.get(path).json() == dict(body, revision=1)
    assert a.get(path).json() == empty
    assert b.post(path, json=body).status_code == 409
    assert c.post(path, json=body).status_code == 403
    assert b.post(path, json=dict(empty, revision=1)).json() == dict(empty, revision=2)


def test_team_incident(clients, monkeypatch):
    a, b, c = clients
    setup(a)
    claim(b, issue(a).json()["code"]).raise_for_status()
    claim(
        c, issue(a, name="viewer", role="observer").json()["code"], name="viewer"
    ).raise_for_status()
    monkeypatch.setattr(db, "snapshot", lambda stamp: {"stamp": stamp})
    cluster = dict(id="g", title="Timeout", count=4, priority=2, services={"api": 4})
    monkeypatch.setattr(incidents, "summarize", lambda *args: dict(clusters=[cluster]))
    ref = dict(
        gid="g", stamp=12345678, minutes=15, mode="semantic", level="", service=""
    )
    path = "/incidents"
    assert c.post(path, json=ref).status_code == 403
    item = a.post(path, json=ref).raise_for_status().json()
    assert b.post(path, json=ref).json() == item
    url = path + "/" + item["id"]
    take = dict(action="take", revision=1)
    assert b.post(url, json=take).status_code == 200
    assert a.post(url, json=take).status_code == 409
    close = dict(action="resolve", revision=2, note="done token=secret")
    assert a.post(url, json=close).status_code == 403
    assert b.post(url, json=close).status_code == 200
    monkeypatch.setattr(db, "snapshot", lambda stamp: None)
    assert a.post(path, json=ref).status_code == 404
    (row,) = c.get(path).json()
    assert row["resolved"] and row["note"] == "done token=[hidden]"
    assert row["summary"]["priority"] == 2 and row["source"] == ref
    assert a.post(url, json=dict(action="reopen", revision=3)).status_code == 200
