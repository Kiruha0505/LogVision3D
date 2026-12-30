"""On the private benchmark stack only. Verify backpressure and recovery."""

import json
import subprocess
import time

import httpx
from pilot_load import ctx, dc, headers, server, tag, url

if __name__ == "__main__":
    assert server("from app import storage as d;print(d.bus.xlen(d.STREAM))") == "0"
    subprocess.run(dc + ["stop", "writer"], check=True)
    try:
        with httpx.Client(
            base_url=url, verify=ctx, trust_env=False, headers=headers
        ) as client:
            for i in range(129):
                batch = [
                    dict(
                        service=tag,
                        level="ERROR",
                        message=f"Timeout in module {tag} component {i} operation {j}",
                    )
                    for j in range(4)
                ]
                res = client.post("/api/v1/logs", json=batch)
                if i < 128:
                    assert res.status_code == 202, res.status_code
                else:
                    assert (
                        res.status_code == 503 and res.headers.get("retry-after") == "5"
                    )
                time.sleep(0.026)
            print("128 accepted, 129th deferred")
    finally:
        subprocess.run(dc + ["start", "writer"], check=True)
    start = time.monotonic()
    while time.monotonic() - start < 120:
        check = server(
            """import json,sys
from app import storage as d
tag=sys.stdin.read()
v=d.snapshot()
stored=d.query('SELECT count() n,uniqExact(key) k FROM logs FINAL WHERE service={svc:String} FORMAT JSONEachRow',{'svc':tag})[0]
print(json.dumps([stored,sum(r[4] for r in v['buckets'] if r[1]==tag),d.bus.xlen(d.STREAM),v['metrics']['encoded']]))""",
            tag,
        )
        stored, n, queue, encoded = json.loads(check)
        if n == 512:
            assert int(stored["n"]) == int(stored["k"]) == 512 and queue == 0
            print(check, round(time.monotonic() - start, 1))
            break
        time.sleep(2)
    else:
        raise RuntimeError(check)
