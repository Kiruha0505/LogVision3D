import asyncio

import httpx
import pytest
from app import main, storage


def test_retry_select_only(monkeypatch):
    calls = []

    def post(url, params, content):
        calls.append(params)
        if len(calls) == 2:
            return httpx.Response(200, text='{"ok":1}\n')
        return httpx.Response(500, headers={"X-ClickHouse-Exception-Code": "241"})

    monkeypatch.setattr(storage.http, "post", post)
    assert storage.query("SELECT 1", {"k": "v"}) == [{"ok": 1}]
    assert len(calls) == 2
    assert calls[1]["param_k"] == "v"
    assert calls[1]["max_threads"] == 1
    assert calls[1]["max_block_size"] < calls[0]["max_block_size"]
    with pytest.raises(RuntimeError, match="HTTP 500"):
        storage.query("INSERT INTO logs FORMAT JSONEachRow", rows=[{"id": 1}])
    assert len(calls) == 3
    with pytest.raises(storage.ReadPressure):
        storage.query("SELECT 1")
    assert len(calls) == 5
    response = asyncio.run(main.read_pressure(None, storage.ReadPressure("private")))
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "2"
    assert b"private" not in response.body
