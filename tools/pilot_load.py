"""Bounded local acceptance test. Only use with the isolated lvprofiling stack."""

import asyncio
import json
import os
import secrets
import ssl
import subprocess
import time
from collections import Counter
from pathlib import Path

import httpx
from websockets.sync.client import connect

root = Path(__file__).resolve().parents[1]
os.chdir(root)
dc = [
    "docker",
    "compose",
    "--env-file",
    ".local/load.env",
    "-p",
    "lvprofiling",
    "-f",
    "compose.yaml",
    "-f",
    "compose.tls.yaml",
]
cfg = dict(
    line.split("=", 1) for line in Path(".local/load.env").read_text().splitlines()
)
assert cfg["COMPOSE_PROJECT_NAME"] == "lvprofiling" and cfg["TLS_PORT"] == "39443"
url = "https://127.0.0.1:39443"
ctx = ssl.create_default_context(cafile="tls/fullchain.pem")
tag = "bench" + secrets.token_hex(4)
creds = dict(username=tag, password=secrets.token_urlsafe(28))
headers = {"Authorization": "Bearer " + cfg["INGEST_TOKEN"]}


def server(code, data=""):
    return (
        subprocess.check_output(
            dc + ["exec", "-T", "backend", "python", "-c", code], input=data.encode()
        )
        .decode()
        .strip()
    )


def stats(values):
    if not values:
        return {}
    values.sort()
    return {
        f"p{q}_ms": round(values[(len(values) * q - 1) // 100] * 1000, 1)
        for q in (50, 95, 99)
    }


async def run():
    soak = os.getenv("LV_SOAK") == "1"
    duration = 300 if soak else 30
    readers = 5 if soak else 1
    server(
        "import sys,json;from app.create_admin import provision,Credentials;provision(Credentials(**json.load(sys.stdin)),'developer')",
        json.dumps(creds),
    )
    async with httpx.AsyncClient(
        base_url=url,
        verify=ctx,
        trust_env=False,
        timeout=15,
        headers={"X-LogVision": "1"},
    ) as c:
        home = await c.get("/")
        assert home.status_code == 200 and "content-security-policy" in home.headers
        login = await c.post("/api/v1/auth/login", json=creds)
        login.raise_for_status()
        assert all(
            k in login.headers["set-cookie"].lower()
            for k in ("secure", "httponly", "samesite=strict")
        )
        print(
            tag,
            login.extensions["network_stream"].get_extra_info("ssl_object").version(),
            flush=True,
        )
        with connect(
            url.replace("https:", "wss:") + "/ws/metrics",
            ssl=ctx,
            origin=url,
            proxy=None,
            additional_headers={"Cookie": "lv_session=" + c.cookies["lv_session"]},
        ) as ws:
            print("WSS", json.loads(ws.recv(timeout=35))["event"], flush=True)
        # No session cookies on ingestion.
        phrases = json.loads(
            server(
                "import json;from app.generator import TOPICS,RARE;print(json.dumps([m for t in TOPICS.values() for m in t[3]]+list(RARE)))"
            )
        )
        async with httpx.AsyncClient(
            base_url=url, verify=ctx, trust_env=False, timeout=12, headers=headers
        ) as agent:
            for rate in (100,) if soak else (100, 500, 1500):
                size = 50
                statuses = Counter()
                reads = Counter()
                timings = []
                latency = []
                ids = set()
                current = tag + str(rate)
                start = time.monotonic()

                async def post(i):
                    batch = [
                        dict(
                            level="ERROR",
                            service=current,
                            message=phrases[j % len(phrases)]
                            + (f" segment-{j % 17}" if soak else "")
                            + " | request_id="
                            + str(j),
                        )
                        for j in range(i, i + size)
                    ]
                    t = time.monotonic()
                    try:
                        r = await agent.post("/api/v1/logs", json=batch)
                        statuses[r.status_code] += 1
                        if r.status_code == 202:
                            ids.update(r.json()["ids"])
                            timings.append(time.monotonic() - t)
                    except httpx.HTTPError:
                        statuses["transport"] += 1

                async def read():
                    t = time.monotonic()
                    try:
                        r = await c.get("/api/v1/clusters")
                        reads[r.status_code] += 1
                        latency.append(time.monotonic() - t)
                    except httpx.HTTPError:
                        reads["transport"] += 1

                jobs = []
                for i in range(0, rate * duration, size):
                    await asyncio.sleep(max(0, start + i / rate - time.monotonic()))
                    jobs.append(asyncio.create_task(post(i)))
                    if i % rate == 0:
                        jobs.extend(asyncio.create_task(read()) for _ in range(readers))
                await asyncio.gather(*jobs)
                end = time.monotonic()
                n = 0
                while time.monotonic() - end < 75:
                    data = (
                        (await c.get("/api/v1/clusters", params={"service": current}))
                        .raise_for_status()
                        .json()
                    )
                    n = sum(g["count"] for g in data["clusters"]) + (
                        data.get("anomalies") or {}
                    ).get("count", 0)
                    if n >= len(ids):
                        break
                    await asyncio.sleep(1)
                delay = time.monotonic() - end
                check = server(
                    """from app import storage as d
import json,sys
print(json.dumps([r['id'] for r in d.query('SELECT id FROM logs FINAL WHERE service={svc:String} FORMAT JSONEachRow',{'svc':sys.stdin.read()})]))""",
                    current,
                )
                rows = json.loads(check)
                print(
                    json.dumps(
                        dict(
                            target_eps=rate,
                            duration_s=round(end - start, 2),
                            accepted=len(ids),
                            status=dict(statuses),
                            write=stats(timings),
                            reads=dict(reads),
                            read=stats(latency),
                            stored=len(rows),
                            missing=len(ids - set(rows)),
                            extra=len(set(rows) - ids),
                            map_events=n,
                            after_last_s=round(delay, 2),
                        )
                    ),
                    flush=True,
                )
                if (
                    n != len(ids)
                    or set(rows) != ids
                    or len(rows) != rate * duration
                    or reads[200] != duration * readers
                ):
                    raise RuntimeError("Stage incomplete")
        await c.post("/api/v1/auth/logout")


if __name__ == "__main__":
    asyncio.run(run())
