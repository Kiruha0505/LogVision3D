import json

import pytest
from app import ingress, main
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def source(monkeypatch):
    monkeypatch.setattr(ingress, "TOKEN", "t" * 64)
    monkeypatch.setattr(ingress, "LIVE", True)
    app = FastAPI()
    app.include_router(ingress.router)
    app.include_router(main.public)
    captured = []
    monkeypatch.setattr(
        main.db.bus, "eval", lambda *args: captured.extend(json.loads(args[-1])) or 1
    )
    monkeypatch.setattr(
        main.db.bus, "xadd", lambda k, v: captured.extend(json.loads(v["batch"]))
    )
    monkeypatch.setattr(main.db.bus, "set", lambda *_: None)
    return TestClient(app), {"Authorization": "Bearer " + "t" * 64}, captured


def payload(*records):
    return {
        "resourceLogs": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "Orders"}},
                        {"key": "secret", "value": {"stringValue": "ignored"}},
                    ]
                },
                "scopeLogs": [{"logRecords": list(records)}],
            }
        ]
    }


def test_json_secrets():
    from app.models import scrub

    assert "private" not in scrub('{"password":"private value"}')
    assert "private" not in scrub("Authorization: Bearer private")


def test_token_and_registration(source):
    client, _h, out = source
    for url in ["/v1/logs", "/api/v1/logs"]:
        for headers in [{}, {"Authorization": "Bearer invalid"}]:
            assert client.post(url, headers=headers, json={}).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/register",
            headers={"X-LogVision": "1"},
            json={"username": "user", "password": "random-test-password"},
        ).status_code
        == 403
    )
    assert not out


def test_otlp(source):
    client, h, out = source
    rec = dict(
        timeUnixNano="1700000000123456789",
        severityNumber=17,
        traceId="a" * 32,
        body={"stringValue": "token=private user@example.org"},
    )
    r = client.post("/v1/logs", headers=h, json=payload(rec))
    assert r.status_code == 200 and r.json() == {}
    (row,) = out
    assert row["ts"] == 1700000000123 and row["service"] == "orders"
    assert row["level"] == "ERROR" and json.loads(row["metadata"]) == {
        "trace_id": "a" * 32
    }
    assert row["message"] == "token=[hidden] [email]"


def test_reject_entire_batch(source):
    c, h, out = source
    assert (
        c.post(
            "/v1/logs", headers=h, json=payload({"body": {"stringValue": "ok"}}, {})
        ).status_code
        == 400
    )
    assert c.post("/v1/logs", headers=h, content=b"binary").status_code == 415
    assert (
        c.post("/v1/logs", headers=h, json={"x": "x" * ingress.LIMIT}).status_code
        == 413
    )
    assert not out


def test_native_and_full_queue(source, monkeypatch):
    c, h, out = source
    row = dict(service="api", level="WARN", message="test")
    assert c.post("/api/v1/logs", headers=h, json=row).status_code == 202
    monkeypatch.setattr(main.db.bus, "eval", lambda *_: 0)
    assert c.post("/api/v1/logs", headers=h, json=row).status_code == 503
    assert len(out) == 1


@pytest.mark.parametrize(
    "line,expected",
    [
        ("WARN timeout", "WARN"),
        ("FATAL failure", "CRITICAL"),
        ("ERROR example", "ERROR"),
        ("started", "INFO"),
    ],
)
def test_plain_file_levels(line, expected):
    assert ingress.level({"body": {"stringValue": line}}) == expected


def test_live_batch_bound(source):
    _,_,out=source
    row=dict(service="api",level="ERROR",message="a"*3900)
    with pytest.raises(main.HTTPException) as error:
        main.enqueue([row] * 1100)
    assert error.value.status_code == 413 and not out


def test_secure_session_cookie(monkeypatch):
    from app import accounts
    from starlette.requests import Request
    from starlette.responses import Response
    monkeypatch.setenv("SECURE_COOKIE","1")
    monkeypatch.setattr(accounts.db.bus,"set",lambda *a,**kw: None)
    monkeypatch.setattr(accounts,"profile",lambda uid: {})
    response=Response()
    accounts.start("demo",Request({"type":"http","headers":[],"scheme":"http","path":"/"}),response)
    cookie=response.headers["set-cookie"].lower()
    assert all(x in cookie for x in ("secure","httponly","samesite=strict"))
