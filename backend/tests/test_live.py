"""Проверка работающего стека. Генератор и настройки пользователя не меняются."""

import json
import os
import secrets
from contextlib import contextmanager
import psycopg
from app import storage as db
from datetime import UTC, datetime

import httpx
import pytest
from websockets.sync.client import connect

HOST = os.getenv("LIVE_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not HOST, reason="Set LIVE_URL for integration checks")


@contextmanager
def account(with_credentials=False):
    name = "test_" + secrets.token_hex(8)
    credentials = dict(username=name, password=secrets.token_urlsafe(24))
    with httpx.Client(
        base_url=HOST + "/api/v1/", timeout=25, headers={"X-LogVision": "1"}
    ) as client:
        uid = (
            client.post("auth/register", json=credentials)
            .raise_for_status()
            .json()["id"]
        )
        try:
            if not client.cookies.get("lv_session"):
                pytest.fail("No session cookie")
            yield (client, credentials) if with_credentials else client
        finally:
            client.post("auth/logout")
            with psycopg.connect(db.PG) as conn:
                conn.execute(
                    "DELETE FROM accounts WHERE id=%s AND username=%s", (uid, name)
                )


def test_admin_roles():
    from app.accounts import Credentials
    from app.create_admin import provision

    with account(True) as (admin, creds), account(True) as (dev, login):
        assert admin.get("admin/users").status_code == 403
        assert dev.post("demo", json=dict(mode="normal")).status_code == 403
        uid = dev.get("auth/me").json()["id"]
        private = dev.post("dashboards", json=dict(name="Private", panels=[])).json()[
            "id"
        ]
        provision(Credentials(**creds))
        assert admin.get("auth/me").status_code == 401
        me = admin.post("auth/login", json=creds).raise_for_status().json()
        assert me["role"] == "admin"
        assert admin.get("dashboards/" + private).json()["role"] == "manager"
        assert (
            admin.get("admin/status").raise_for_status().json()["ch_bytes"] is not None
        )
        assert any(r["id"] == uid for r in admin.get("admin/users").json())
        settings = admin.get("admin/settings").raise_for_status().json()
        assert (
            admin.put("admin/settings", json={**settings, "days": 0}).status_code == 422
        )
        assert (
            admin.put(
                "admin/settings", json={**settings, "similarity": 1.5}
            ).status_code
            == 422
        )
        if settings["days"] > 1:
            assert (
                admin.put("admin/settings", json={**settings, "days": 1}).status_code
                == 409
            )
        payload = dict(role="observer", blocked=True)
        assert admin.put("admin/users/" + me["id"], json=payload).status_code == 409
        admin.put("admin/users/" + uid, json=payload).raise_for_status()
        assert dev.get("auth/me").status_code == 401
        assert dev.post("auth/login", json=login).status_code == 403
        admin.put(
            "admin/users/" + uid, json=dict(role="observer", blocked=False)
        ).raise_for_status()
        assert dev.get("auth/me").status_code == 401
        assert dev.post("auth/login", json=login).json()["role"] == "observer"
        assert dev.get("dashboards/" + private).json()["role"] == "viewer"
        assert (
            dev.post("dashboards", json=dict(name="No", panels=[])).status_code == 403
        )
        assert dev.post("logs", json=[]).status_code == 403
        assert dev.delete("dashboards/" + private + "?revision=1").status_code == 403
        assert dev.get("admin/audit").status_code == 403
        assert any(
            login["username"] in r["target"] for r in admin.get("admin/audit").json()
        )
        admin.delete("dashboards/" + private + "?revision=1").raise_for_status()


def test_login_session():
    with account(True) as (client, credentials):
        body = dict(name="Старт", panels=[])
        uid = client.post("dashboards", json=body).raise_for_status().json()["id"]
        client.put("dashboards/home", json={"home": uid}).raise_for_status()
        old = client.cookies["lv_session"]
        client.post("auth/logout").raise_for_status()
        client.cookies.set("lv_session", old)
        assert client.get("auth/me").status_code == 401
        client.cookies.clear()
        assert (
            client.post("auth/login", json=credentials)
            .raise_for_status()
            .json()["home"]
            == uid
        )
        assert client.cookies["lv_session"] != old
        client.put("dashboards/home", json={"home": None}).raise_for_status()
        assert client.get("auth/me").json()["home"] is None


def test_access_and_home():
    with account() as owner, account() as other:
        name = other.get("auth/me").json()["username"]
        body = {"name": "Private", "panels": []}
        uid = owner.post("dashboards", json=body).raise_for_status().json()["id"]
        url = "dashboards/" + uid
        share_url = url + "/shares"

        def grant(role):
            return (
                owner.put(share_url, json=dict(username=name, role=role))
                .raise_for_status()
                .json()
            )

        assert other.get(url).status_code == 404
        assert all(d["id"] != uid for d in other.get("dashboards").json())
        assert other.put("dashboards/home", json={"home": uid}).status_code == 404
        assert grant("viewer")[0]["role"] == "viewer"
        assert other.get(url).json()["role"] == "viewer"
        assert other.put(url + "?revision=1", json=body).status_code == 403
        assert other.put("dashboards/home", json={"home": uid}).status_code == 200
        assert other.get("auth/me").json()["home"] == uid
        assert owner.get("auth/me").json()["home"] is None
        grant("editor")
        assert other.put(url + "?revision=1", json=body).status_code == 200
        assert other.delete(url + "?revision=2").status_code == 403
        assert (
            other.put(share_url, json=dict(username=name, role="revoke")).status_code
            == 403
        )
        assert grant("revoke") == []
        assert other.get(url).status_code == 404
        assert other.get("auth/me").json()["home"] is None
        owner.put("dashboards/home", json={"home": uid}).raise_for_status()
        owner.delete(url + "?revision=2").raise_for_status()
        assert owner.get("auth/me").json()["home"] is None
        other.post("auth/logout").raise_for_status()
        assert other.get("dashboards").status_code == 401
        assert other.get("clusters").status_code == 401


def test_dashboard_storage():
    chart = dict(
        group="topic",
        minutes=60,
        metric="count",
        view="lines",
        text="сбой",
        filters=dict(service=[], topic=[], level=["CRITICAL"]),
    )
    panel = dict(id="a", title="Тест", config=chart, x=0, y=0, w=6, h=4)
    body = dict(name="Тест API", panels=[panel, dict(panel, id="b", x=6)])
    with account() as client:
        created = client.post("dashboards", json=body).raise_for_status().json()
        url = "dashboards/" + created["id"]
        try:
            assert any(
                r["id"] == created["id"] for r in client.get("dashboards").json()
            )
            assert client.get(url).json()["panels"] == body["panels"]
            revision = {"revision": created["revision"]}
            panel["w"] = 7
            assert client.put(url, params=revision, json=body).status_code == 422
            panel.update(y=4, h=5, w=12)
            saved = (
                client.put(url, params=revision, json=body).raise_for_status().json()
            )
            assert saved["revision"] == created["revision"] + 1
            assert client.put(url, params=revision, json=body).status_code == 409
            assert client.delete(url, params=revision).status_code == 409
            assert client.get(url).json()["panels"] == body["panels"]
        finally:
            latest = client.get(url).raise_for_status().json()
            client.delete(
                url, params={"revision": latest["revision"]}
            ).raise_for_status()
        assert client.get(url).status_code == 404


def test_custom_chart():
    with account() as client:
        stamp = client.get("clusters").raise_for_status().json()["stamp"]
        args = dict(stamp=stamp, minutes=15)
        cube = client.get("chart", params=args).raise_for_status().json()
        plain = client.get("activity", params=args).raise_for_status().json()
        for svc, levels in plain["series"].items():
            for level, counts in levels.items():
                parts = [
                    r["counts"]
                    for r in cube["series"]
                    if r["service"] == svc and r["level"] == level
                ]
                assert list(map(sum, zip(*parts))) == counts
        row = next(r for r in cube["series"] if r["topic"] and sum(r["counts"][30:]))
        slot = next(i for i in range(30, 60) if row["counts"][i])
        end = stamp - (59 - slot) * cube["step"]
        filters = dict(
            stamp=end,
            seconds=30,
            dictionary=stamp,
            topics=row["topic"],
            levels=row["level"],
            services=[row["service"], "missing-test-service"],
            limit=200,
        )
        logs = client.get("logs", params=filters).raise_for_status().json()
        assert len(logs) == min(row["counts"][slot], 200)
        assert all(
            r["level"] == row["level"] and r["service"] == row["service"] for r in logs
        )
        needle = logs[0]["message"][:10]
        subset = (
            client.get("chart", params={**args, "contains": needle})
            .raise_for_status()
            .json()
        )
        n = sum(
            r["counts"][slot]
            for r in subset["series"]
            if r["topic"] == row["topic"]
            and r["service"] == row["service"]
            and r["level"] == row["level"]
        )
        filtered = (
            client.get("logs", params={**filters, "contains": needle})
            .raise_for_status()
            .json()
        )
        assert len(filtered) == min(n, 200) > 0


def test_activity_matches_journal():
    with account() as client:
        stamp = client.get("clusters").raise_for_status().json()["stamp"]
        args = {"stamp": stamp, "minutes": 15}
        assert client.get("activity", params={**args, "minutes": 17}).status_code == 422
        data = client.get("activity", params=args).raise_for_status().json()
        assert data["step"] == 30000 and data["series"]
        for levels in data["series"].values():
            assert all(
                len(counts) == 60 and min(counts) >= 0 for counts in levels.values()
            )
        for slot in (29, 30, 58):
            end = stamp - (59 - slot) * data["step"]
            n = sum(
                counts[slot]
                for levels in data["series"].values()
                for level, counts in levels.items()
                if level in ("ERROR", "CRITICAL")
            )
            params = dict(stamp=end, seconds=30, errors_only=True, limit=200)
            rows = client.get("logs", params=params).raise_for_status().json()
            assert len(rows) == min(n, 200)
            assert all(
                end - 30000 < r["ts"] <= end and r["level"] in ("ERROR", "CRITICAL")
                for r in rows
            )


def test_dashboard():
    with account() as client:
        for mode in ("semantic", "projected"):
            response = client.get("clusters", params={"mode": mode})
            snapshot = response.raise_for_status().json()
            assert not snapshot["error"] and snapshot["clusters"]
            c = snapshot["clusters"][0]
            args = {"mode": mode, "stamp": snapshot["stamp"]}
            rows = (
                client.get(f"clusters/{c['id']}/logs", params=args)
                .raise_for_status()
                .json()
            )
            assert rows and len(rows[0]["xyz"]) == 3
            anchor = rows[0]
            context = (
                client.get(f"logs/{anchor['id']}/context").raise_for_status().json()
            )
            keys = [(r["ts"], r["id"]) for r in context]
            assert keys == sorted(set(keys))
            index = keys.index((anchor["ts"], anchor["id"]))
            assert index <= 5 and len(keys) - index - 1 <= 5
            assert all(
                r["service"] == anchor["service"]
                and abs(r["ts"] - anchor["ts"]) <= 300000
                for r in context
            )
            for flag in ("oldest", "typical"):
                sample = (
                    client.get(
                        f"clusters/{c['id']}/logs",
                        params={**args, flag: True, "limit": 1},
                    )
                    .raise_for_status()
                    .json()
                )
                assert len(sample) == 1
                if flag == "oldest":
                    assert sample[0]["ts"] == c["first"]
            trace_id = rows[0]["metadata"].get("trace_id")
            if trace_id:
                chain = (
                    client.get("traces", params={"trace_id": trace_id})
                    .raise_for_status()
                    .json()
                )
                first = chain[0]
                tail = (
                    client.get(
                        "traces",
                        params=dict(
                            trace_id=trace_id,
                            after_ts=first["ts"],
                            after_id=first["id"],
                        ),
                    )
                    .raise_for_status()
                    .json()
                )
                assert tail[: len(chain) - 1] == chain[1:]
                assert chain and all(
                    row["metadata"]["trace_id"] == trace_id for row in chain
                )
                assert [row["ts"] for row in chain] == sorted(
                    row["ts"] for row in chain
                )
            assert rows[0]["service"] in c["services"] and rows[0]["level"] != "INFO"
            assert (
                client.get("logs/" + rows[0]["id"]).json()["message"]
                == rows[0]["message"]
            )
            assert (
                client.get(f"clusters/{c['id']}/wordcloud", params=args).json()
                == c["words"]
            )
            assert client.get("anomalies", params=args).json() == snapshot["anomalies"]
            args["service"] = rows[0]["service"]
            args["level"] = rows[0]["level"]
            filtered = client.get("clusters", params=args).json()
            assert all(
                list(g["services"]) == [args["service"]] for g in filtered["clusters"]
            )
        assert client.get("history").raise_for_status().json()
        assert client.get("demo").raise_for_status().json()["scenarios"]
        assert client.post("logs", json={"service": "invalid!"}).status_code == 422


def test_realtime_delivery():
    with (
        account() as client,
        connect(
            HOST.replace("http", "ws", 1) + "/ws/metrics",
            proxy=None,
            origin=HOST,
            additional_headers={"Cookie": "lv_session=" + client.cookies["lv_session"]},
        ) as ws,
    ):
        # INFO проверяет приём и маскирование, не меняя семантические группы.
        row = {
            "service": "test",
            "timestamp": datetime.now(UTC).isoformat(),
            "level": "INFO",
            "message": "LogVision test token=example",
            "metadata": {"password": "private"},
        }
        uid = client.post("logs", json=row).raise_for_status().json()["ids"][0]
        for _ in range(5):
            if json.loads(ws.recv(timeout=45))["event"] == "cluster:updated":
                reply = client.get("logs/" + uid)
                if reply.status_code == 200:
                    assert "private" not in reply.text and "example" not in reply.text
                    return
        pytest.fail("No update with ingested log")
