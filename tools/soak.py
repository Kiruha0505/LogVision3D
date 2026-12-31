"""One bounded run against a fresh localhost-only Live installation."""

import asyncio
import json
import os
import secrets
import ssl
import subprocess
import sys
import time
from collections import Counter, defaultdict
from contextlib import AsyncExitStack
from pathlib import Path

import httpx
from websockets.asyncio.client import connect

root = Path(__file__).resolve().parents[1]
os.chdir(root)
dc = [
    "docker",
    "compose",
    "-p",
    "lvsoak",
    "-f",
    "compose.yaml",
    "-f",
    "compose.tls.yaml",
]
cfg = dict(
    line.split("=", 1) for line in Path(".env").read_text().splitlines() if "=" in line
)
if (
    cfg.get("COMPOSE_PROJECT_NAME") != "lvsoak"
    or cfg.get("TLS_PORT") != "39264"
    or cfg.get("LOGVISION_MODE") != "live"
    or cfg.get("ALLOW_SHARED_INGEST") != "0"
    or sys.argv[1:] not in (["--minute"], ["--hour"])
):
    raise SystemExit("Use a fresh dedicated lvsoak installation and --minute or --hour")
seconds = 60 if sys.argv[1] == "--minute" else 3600
if (
    subprocess.check_output(dc + ["port", "frontend", "443"], text=True).strip()
    != "127.0.0.1:39264"
):
    raise SystemExit("Wrong local port binding")
url = "https://127.0.0.1:" + cfg["TLS_PORT"]
ctx = ssl.create_default_context(cafile="tls/fullchain.pem")


def client():
    return httpx.AsyncClient(
        base_url=url + "/api/v1/",
        verify=ctx,
        trust_env=False,
        timeout=12,
        headers={"X-LogVision": "1"},
    )


info = {}


async def account(c, name, master=None, role="developer"):
    if master:
        await asyncio.sleep(0.7)
        code = (
            (
                await master.post(
                    "admin/access",
                    json=dict(
                        username=name,
                        role=role,
                        kind="invite",
                        confirmation=info["teamadmin"]["password"],
                    ),
                )
            )
            .raise_for_status()
            .json()["code"]
        )
    else:
        code = Path(".local/first-admin.txt").read_text().strip()
    creds = dict(username=name, password=secrets.token_urlsafe(24))
    data = (
        (
            await c.post(
                "auth/redeem",
                json=dict(**creds, code=code, kind="join" if master else "setup"),
            )
        )
        .raise_for_status()
        .json()
    )
    info[name] = creds

    return data


services = ["inventory", "gateway", "orders", "payment", "auth"]
samples = [
    "Database pool exhausted",
    "Отказ подключения к PostgreSQL",
    "Upstream timed out",
    "Сервис не ответил вовремя",
    "Worker memory exhausted",
    "Нехватка памяти",
    "Payment transaction failed",
    "Транзакция отклонена",
    "Connection refused by upstream",
    "Ошибка подключения",
    "Invalid session",
    "Неверный токен авторизации",
    "Unable to read cache",
    "Кеш не отвечает",
    "Redis timeout",
]


async def run():
    if Path(".local/start").exists():
        raise SystemExit("Use a fresh installation")
    async with AsyncExitStack() as stack:
        admin = await stack.enter_async_context(client())
        await account(admin, "teamadmin")
        clients = [admin]
        for i in range(1, 5):
            c = await stack.enter_async_context(client())
            await account(
                c, "tester" + str(i), admin, "observer" if i == 4 else "developer"
            )
            clients.append(c)
        if len({c.cookies["lv_session"] for c in clients}) != 5:
            raise RuntimeError("Missing sessions")
        if "source" not in info:
            info["source"] = (
                (
                    await admin.post(
                        "admin/sources",
                        json=dict(
                            label="hour",
                            services=services,
                            confirmation=info["teamadmin"]["password"],
                        ),
                    )
                )
                .raise_for_status()
                .json()
            )

        sender = await stack.enter_async_context(client())
        sender.headers["Authorization"] = "Bearer " + info["source"]["token"]
        metrics = defaultdict(list)
        states = Counter()
        updates = Counter()
        peruser = Counter()
        active = set()
        ids = stack.enter_context(open(".local/ids", "x"))
        out = stack.enter_context(open(".local/measurements", "x"))
        age = []
        start = time.monotonic()
        Path(".local/start").write_text(str(time.time()))
        print("Started", time.ctime(), flush=True)

        def elapsed():
            return time.monotonic() - start

        async def query(c, op, path, user, **kwargs):
            t = elapsed()
            try:
                r = await c.request("POST" if op == "post" else "GET", path, **kwargs)
                status = str(r.status_code)
                if r.is_success:
                    data = r.json()
                    if op == "post":
                        ids.write("\n".join(data["ids"]) + "\n")
                    elif op == "map" and user == 0:
                        age.append(round(time.time() - data["stamp"] / 1000, 3))
                    elif op == "status":
                        print(
                            "queue",
                            data["queue"],
                            "age",
                            data["queue_age"],
                            "writer",
                            data["writer"],
                            "model",
                            data["worker"],
                            "bad",
                            data["rejected"],
                            flush=True,
                        )
            except Exception as e:
                status = type(e).__name__
            cost = round((elapsed() - t) * 1000, 2)
            metrics[op].append(cost)
            states[op + "." + status] += 1
            peruser[str(user) + "." + status] += 1
            out.write(f"{t:.3f} {user} {op} {status} {cost}\n")

        async def watch(i, c):
            while elapsed() < seconds:
                try:
                    async with connect(
                        url.replace("https:", "wss:") + "/ws/metrics",
                        ssl=ctx,
                        origin=url,
                        proxy=None,
                        additional_headers={
                            "Cookie": "lv_session=" + c.cookies["lv_session"]
                        },
                    ) as ws:
                        async for msg in ws:
                            updates[str(i) + "." + json.loads(msg)["event"]] += 1
                except Exception as e:
                    updates[type(e).__name__] += 1
                    await asyncio.sleep(2)

        sockets = [asyncio.create_task(watch(i, c)) for i, c in enumerate(clients)]

        def add(*a, **kw):
            job = asyncio.create_task(query(*a, **kw))
            active.add(job)
            job.add_done_callback(active.discard)

        def report():
            ids.flush()
            out.flush()
            print(
                json.dumps(
                    dict(
                        seconds=round(elapsed(), 2),
                        status=states,
                        users=peruser,
                        wss=updates,
                        age_max=max(age or [0]),
                        inflight=len(active),
                    )
                ),
                flush=True,
            )

        for step in range(seconds * 2):
            await asyncio.sleep(max(0, step * 0.5 - elapsed()))
            if elapsed() - step * 0.5 > 30 or len(active) > 96:
                raise RuntimeError("stand overloaded or clock interrupted")
            batch = []
            for j in range(50):
                n = step * 50 + j
                batch.append(
                    dict(
                        service=services[(n // 3) % 5],
                        level="CRITICAL"
                        if n % 31 == 0
                        else "WARN"
                        if n % 4 == 0
                        else "ERROR",
                        message=samples[n % 15]
                        + f" shard-{(n // 15) % 8} | request_id={n}",
                        metadata={
                            "trace_id": str(n // 5),
                            "token": "synthetic_private_value",
                        },
                    )
                )
            add(
                sender,
                "post",
                "logs",
                "agent",
                json=batch,
                headers={"Idempotency-Key": f"soak-{step}"},
            )
            if step % 2 == 0:
                sec = step // 2
                for i, c in enumerate(clients):
                    if i == 1 and sec % 4 == 0:
                        add(c, "logs", "logs?limit=30", i)
                    elif i == 2 and sec % 10 == 0:
                        add(
                            c,
                            "activity",
                            "activity?minutes=15&stamp=" + str(int(time.time() * 1000)),
                            i,
                        )
                    elif i == 3 and sec % 5 == 0:
                        add(c, "filtered", "clusters?service=payment", i)
                    else:
                        add(c, "map", "clusters", i)
                if sec % 30 == 0:
                    add(admin, "status", "admin/status", "monitor")
            if step and step % 120 == 0:
                report()
        await asyncio.sleep(max(0, seconds - elapsed()))
        await asyncio.gather(*active)
        report()
        for job in sockets:
            job.cancel()
        await asyncio.gather(*sockets, return_exceptions=True)
        Path(".local/end").write_text(str(time.time()))
        if (
            states["post.202"] != seconds * 2
            or sum(peruser[str(i) + ".200"] for i in range(5)) != seconds * 5
            or states["status.200"] != seconds // 30
        ):
            raise RuntimeError("Incomplete HTTP profile")
        if not all(
            any(
                k.startswith(str(i) + ".") and not k.endswith(".heartbeat")
                for k in updates
            )
            for i in range(5)
        ):
            raise RuntimeError("Missing WSS notifications")
        for op, values in sorted(metrics.items()):
            ordered = sorted(values)
            print(
                op,
                {
                    f"p{q}_ms": ordered[(len(ordered) * q - 1) // 100]
                    for q in (50, 95, 99)
                },
            )


def reconcile():
    expected = Counter(Path(".local/ids").read_text().splitlines())
    if len(expected) != seconds * 100 or any(v != 1 for v in expected.values()):
        raise RuntimeError("Unexpected number of accepted IDs")
    code = """from app import storage as db
for row in db.query("SELECT id FROM logs FINAL FORMAT JSONEachRow"):
 print(row["id"])"""
    for _ in range(12):
        actual = Counter(
            subprocess.check_output(
                dc + ["exec", "-T", "backend", "python", "-c", code], text=True
            ).splitlines()
        )
        if actual == expected:
            print("Verified", len(actual), "unique stored events")
            return
        time.sleep(2)
    raise RuntimeError(
        f"Missing {sum((expected - actual).values())}, unexpected {sum((actual - expected).values())}"
    )


if __name__ == "__main__":
    asyncio.run(run())
    reconcile()
