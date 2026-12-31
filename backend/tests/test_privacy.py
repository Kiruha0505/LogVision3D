import json

import pytest

from app.models import Log, scrub


@pytest.mark.parametrize(
    "message",
    [
        'passphrase="two sentinel words"',
        r'{"password":"escaped \" sentinel"}',
        'credentials="sentinel truncated',
        "Authorization: Bearer   sentinel",
        "Basic c2VudGluZWw=",
        "eyJheader.sentinel.fake",
        "-----BEGIN RSA PRIVATE KEY-----\nsentinel\n-----END RSA PRIVATE KEY-----",
        "-----BEGIN PRIVATE KEY-----\nsentinel",
        "X-Auth: sentinel",
        "pwd=sentinel",
        "user.sentinel@example.org",
    ],
)
def test_redaction_before_storage(message, monkeypatch):
    monkeypatch.setenv("INGEST_METADATA_FIELDS", "*")
    row = Log(
        service="app", level="WARN", message=message, metadata={"note": message}
    ).normalized()
    for part in (row["text"], row["message"], json.loads(row["metadata"])["note"]):
        assert "sentinel" not in part and "c2VudGluZWw" not in part
        assert "[hidden]" in part or "[email]" in part


def test_keep_diagnostics(monkeypatch):
    monkeypatch.setenv("INGEST_METADATA_FIELDS", "trace_id,client_key")
    row = Log(
        service="app",
        level="ERROR",
        message="Invalid session",
        metadata={"trace_id": "abc", "client_key": "sentinel", "customer": "private"},
    ).normalized()
    assert json.loads(row["metadata"]) == {"trace_id": "abc", "client_key": "[hidden]"}
    assert (
        scrub("JWT signature verification failed")
        == "JWT signature verification failed"
    )
    assert scrub("a" * 4096) == "a" * 4096
