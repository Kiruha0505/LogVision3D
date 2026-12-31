"""Fresh, disposable Live install only. TLS, scoped keys, duplicates and revoke."""

import json
import secrets
import ssl
import time
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import (
    build_opener,
    HTTPCookieProcessor,
    HTTPSHandler,
    ProxyHandler,
    Request,
)

root = Path(__file__).resolve().parents[1]
env = dict(
    line.split("=", 1)
    for line in (root / ".local/qa-live/.env").read_text().splitlines()
    if "=" in line
)
assert env["COMPOSE_PROJECT_NAME"] == "lvqa39158" and env["TLS_PORT"] == "39158"
url = "https://127.0.0.1:39158/api/v1/"
cookies = CookieJar()
opener = build_opener(
    ProxyHandler({}),
    HTTPCookieProcessor(cookies),
    HTTPSHandler(
        context=ssl.create_default_context(cafile=str(root / "tls/fullchain.pem"))
    ),
)


def call(path, body=None, code=200, method=None, **headers):
    request = Request(
        url + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"X-LogVision": "1", "Content-Type": "application/json", **headers},
    )
    try:
        with opener.open(request, timeout=15) as result:
            assert result.status == code, (path, result.status, code)
            return json.load(result)
    except HTTPError as exc:
        assert exc.code == code, (path, exc.code, code)


def run():
    for _ in range(45):
        try:
            if call("auth/setup")["first"]:
                break
        except (URLError, AssertionError):
            pass
        time.sleep(2)
    else:
        raise RuntimeError("Need a healthy, unused Live test deployment")
    password = secrets.token_urlsafe(24)
    setup_code = (root / ".local/qa-live/.local/first-admin.txt").read_text().strip()
    call(
        "auth/redeem",
        dict(kind="setup", username="testadmin", password=password, code=setup_code),
    )
    assert any(c.secure for c in cookies)
    print("TLS, bootstrap and secure cookie OK")
    path = "admin/sources"
    auth = dict(label="lab", services=["lab"], confirmation=password)
    a, b = [call(path, auth, 201) for _ in range(2)]
    assert a["token"] not in str(call(path))
    head = {"Authorization": "Bearer " + a["token"], "Idempotency-Key": "sample"}
    row = dict(service="lab", message="test ERROR token=private", level="CRITICAL")
    call("logs", dict(row, service="other"), 403, **head)
    first = call("logs", row, 202, **head)
    assert first == call("logs", row, 202, **head)
    call("logs", dict(row, message="changed"), 409, **head)
    call(path + "/" + a["id"], method="DELETE")
    call("logs", row, 401, **head)
    head["Authorization"] = "Bearer " + b["token"]
    assert call("logs", row, 202, **head) != first
    print("Scoped sources, idempotency, independent revocation OK")
    for _ in range(60):
        try:
            snapshot = call("clusters")
            if snapshot.get("critical_events") == 2:
                logs = call("logs?level=CRITICAL")
                assert len(logs) == 2 and "private" not in str(logs)
                print(
                    "Writer, redaction, journal, analysis and critical event reconciliation OK"
                )
                return
        except AssertionError:
            pass
        time.sleep(2)
    raise RuntimeError("Missing analyzed test batch")


if __name__ == "__main__":
    run()
