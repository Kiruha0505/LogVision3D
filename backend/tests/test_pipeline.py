import numpy as np
from app import main
from app.analysis import Encoder, classify, compare
from app.generator import RARE, TOPICS, batch
from app.models import Log
from app.summary import summarize
from fastapi.testclient import TestClient


def test_ingestion(monkeypatch):
    monkeypatch.setattr(main.ingress, "LIVE", False)
    entries = []
    monkeypatch.setitem(
        main.app.dependency_overrides, main.ingestion_access, lambda: None
    )
    monkeypatch.setattr(main.db.bus, "xadd", lambda key, data: entries.append(data))
    monkeypatch.setattr(main.db.bus, "set", lambda *a: None)
    client = TestClient(main.app)
    assert client.post("/api/v1/logs", json=[]).status_code == 422
    assert client.post("/api/v1/logs", json={"service": "bad!"}).status_code == 422
    raw = {
        "service": "Auth",
        "level": "WARN",
        "message": "user me@domain.com password=secret123",
        "metadata": {"token": "confidential"},
    }
    assert client.post("/api/v1/logs", json=raw).status_code == 202
    assert all(
        x not in str(entries) for x in ["me@domain.com", "secret123", "confidential"]
    )
    assert (
        client.post("/api/v1/demo", json={"mode": "bad", "rate": 70}).status_code == 403
    )


def test_templates():
    msg = "JWT token signature verification failed"
    assert Log(service="auth", level="WARN", message=msg).normalized()["message"] == msg
    record = batch("cascade", 0, 200, 1)[0]
    value = Log(**record).normalized()
    assert "request_id" not in value["text"]
    assert "request_id" in value["message"]


def test_cascade_path():
    rows = batch("cascade", 0, 40, 4)
    assert len(rows) == 4
    assert [r["service"] for r in rows[:3]] == ["database", "payment", "gateway"]
    assert len({r["metadata"]["trace_id"] for r in rows[:3]}) == 1
    assert rows[0]["timestamp"] < rows[1]["timestamp"] < rows[2]["timestamp"]
    assert len(batch("cascade", 0, 40, 1)) == 1


def test_priority():
    groups = [{"keys": [k], "id": k} for k in ["a", "b"]]
    data = {
        "stamp": 1000000,
        "groups": {"semantic": groups},
        "omitted": 0,
        "metrics": {},
        "buckets": [
            ["a", "mail", "WARN", 33, 1000, 998000, 999000],
            ["b", "payment", "CRITICAL", 33, 1, 998000, 999000],
        ],
    }
    top = summarize(data)["clusters"][0]
    assert top["id"] == "b"
    assert round(sum(top["factors"].values())) == top["score"]
    assert top["rate_comparison"] == {"recent": 1, "previous": 0, "seconds": 120}
    assert len(summarize(data, service="mail")["clusters"]) == 1
    assert not summarize(data, level="ERROR")["clusters"]


def test_real_model():
    pairs = [(text, i) for i, t in enumerate(TOPICS.values()) for text in t[3]] + [
        (t, -1) for t in RARE
    ]
    encoder = Encoder()
    short, long = encoder.tokenizer.encode_batch(["Ошибка доступа", "timeout " * 500])
    assert len(short.ids) == len(long.ids) == 128
    assert short.attention_mask[-1] == 0 and short.ids[-1] == 1
    assert all(long.attention_mask)
    x = encoder.encode([t for t, _ in pairs])
    assert x.shape == (len(pairs), 384)
    assert np.allclose(np.linalg.norm(x, axis=1), 1)
    xyz, groups, scores = compare(x, [i for _, i in pairs])
    assert xyz.shape == (len(pairs), 3) and np.isfinite(xyz).all()
    assert scores["semantic"]["ari"] > 0.8
    assert groups["semantic"][0] == groups["semantic"][1] != groups["semantic"][9]
    assert classify(x[:2]).tolist() == [-1, -1]


def test_filter_before_queue(monkeypatch):
    monkeypatch.setenv("INGEST_METADATA_FIELDS", "trace_id, session_id, note")
    raw = Log(
        service="demo",
        level="WARN",
        message="db postgresql://alice:privatepass@db.local/data?signature=privatesig",
        metadata={
            "trace_id": "abc",
            "session_id": "privatesession",
            "customer": "privatecustomer",
            "note": "Cookie: a=privatea; b=privateb",
        },
    )
    row = raw.normalized()
    assert "private" not in str(row) and "customer" not in row["metadata"]
    assert "abc" in row["metadata"] and "db.local" in row["message"]
    monkeypatch.setenv("INGEST_METADATA_FIELDS", "")
    assert raw.normalized()["metadata"] == "{}"


def test_current_view_invalidates(monkeypatch):
    state = ["100", None]
    calls = []
    monkeypatch.setattr(main, "_views", main.CurrentViews())
    monkeypatch.setattr(main.db.bus, "mget", lambda *args: state)
    monkeypatch.setattr(
        main, "require_snapshot", lambda stamp: {"stamp": int(state[0])}
    )

    def build(data, mode, minutes, service, level):
        calls.append(minutes)
        return data

    monkeypatch.setattr(main, "summarize", build)
    for _ in range(2):
        main.current_clusters("semantic", 15, "", "")
    assert calls == [15]
    state[0] = "101"
    assert b"101" in main.current_clusters("semantic", 15, "", "").body
    state[1] = "offline"
    assert b"offline" in main.current_clusters("semantic", 15, "", "").body
    main.current_clusters("semantic", 5, "", "")
    assert calls == [15, 15, 15, 5]
