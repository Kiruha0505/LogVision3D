"""Single queue reader. Delete only after ClickHouse confirms the insert."""

import json
import time

from . import storage as db


def write_once():
    records = db.bus.xrange(db.STREAM, count=20)
    rows, ids = [], []
    for key, fields in records:
        try:
            batch = json.loads(fields["batch"])
            required = {
                "id",
                "ts",
                "service",
                "level",
                "message",
                "metadata",
                "text",
                "key",
            }
            if (
                not isinstance(batch, list)
                or not batch
                or not all(
                    isinstance(row, dict) and set(row) == required for row in batch
                )
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError):
            # A corrupt envelope cannot be retried as a valid insert. No payload in diagnostics.
            with db.bus.pipeline() as pipe:
                pipe.xadd(
                    "writer:rejected",
                    {"entry": key, "reason": "invalid_batch"},
                    maxlen=1000,
                    approximate=False,
                )
                pipe.expire("writer:rejected", 86400)
                pipe.xdel(db.STREAM, key)
                pipe.execute()
            continue
        rows.extend(batch)
        ids.append(key)
    if ids:
        db.query(
            "INSERT INTO logs (id,ts,service,level,message,metadata,text,key) FORMAT JSONEachRow",
            rows=rows,
        )
        db.bus.xdel(db.STREAM, *ids)
    return len(records)


def run():
    delay = 1
    while True:
        try:
            # One reader per installation, including during a rolling restart.
            with db.bus.lock("writer:lease", timeout=120, blocking_timeout=2):
                size = write_once()
                db.bus.set("writer:alive", "1", ex=60)
                db.bus.delete("writer:error")
            delay = 1
            if size < 20:
                time.sleep(0.35)
        except Exception as exc:
            print("Writer retry:", type(exc).__name__, flush=True)
            try:
                db.bus.set("writer:error", type(exc).__name__)
            except db.redis.RedisError:
                pass
            time.sleep(delay)
            delay = min(15, delay * 2)


if __name__ == "__main__":
    run()
