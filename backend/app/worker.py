"""Один потребитель Redis Streams. Подтверждение после записи пачки в ClickHouse."""

import hashlib
from pathlib import Path
import time
from collections import Counter

import numpy as np

from . import storage as db
from .analysis import Encoder, compare, describe


def select_templates(data, limit=1500):
    """Prioritize critical templates, keeping deterministic tie breaks."""
    totals, critical = Counter(), Counter()
    for row in data:
        totals[row["key"]] += int(row["n"])
        if row["level"] == "CRITICAL":
            critical[row["key"]] += int(row["n"])
    top = set(sorted(totals, key=lambda k: (-critical[k], -totals[k], k))[:limit])
    excluded = Counter()
    for row in data:
        if row["key"] not in top:
            excluded[(row["service"], row["level"], int(row["bucket"]))] += int(
                row["n"]
            )
    return top, [[*k, n] for k, n in excluded.items()]


def embedding_prefix(model: Path, runtime: str, tokenizer: str) -> str:
    """Keep cached embeddings isolated across inference and tokenizer upgrades."""
    digest = hashlib.sha256(
        f"normalizer-v1:mean-pooling-128:ort={runtime}:tokenizers={tokenizer}:".encode()
    )
    for name in ("model_quint8_avx2.onnx", "tokenizer.json"):
        with (model / name).open("rb") as f:
            digest.update(hashlib.file_digest(f, "sha256").digest())
    return digest.hexdigest()[:20] + ":"


class Analyzer:
    def __init__(self):
        import onnxruntime
        import tokenizers

        self.encoder = Encoder()
        model = Path(__file__).resolve().parents[1] / "model"
        self.prefix = embedding_prefix(model, onnxruntime.__version__, tokenizers.__version__)
        self.vectors = {}
        self.last = None
        self.groups = {}
        self.metrics = {}

    def analyze(self, templates, config):
        keys = sorted(templates)
        if self.last == (keys, config):
            return self.groups, self.metrics
        start = time.perf_counter()
        if not self.vectors and keys:
            saved = db.query(
                "SELECT key, vector FROM embeddings FINAL WHERE startsWith(key,{prefix:String}) LIMIT 5000 FORMAT JSONEachRow",
                {"prefix": self.prefix},
            )
            self.vectors.update(
                {r["key"].removeprefix(self.prefix): r["vector"] for r in saved}
            )
        new = [k for k in keys if k not in self.vectors]
        if new:
            vectors = self.encoder.encode([templates[k] for k in new])
            data = [
                {"key": self.prefix + k, "vector": v.tolist()}
                for k, v in zip(new, vectors)
            ]
            db.query(
                "INSERT INTO embeddings (key,vector) FORMAT JSONEachRow", rows=data
            )
            self.vectors.update(
                {r["key"].removeprefix(self.prefix): r["vector"] for r in data}
            )
        self.vectors = {k: self.vectors[k] for k in keys}
        samples = np.asarray(list(self.vectors.values()), dtype=np.float32).reshape(
            -1, 384
        )
        xyz, results, metrics = compare(samples, **config)
        groups = {}
        for mode, labels in results.items():
            items = []
            previous = self.groups.get(mode, [])
            used = set()
            for label in sorted(set(labels)):
                indexes = np.where(labels == label)[0]
                members = [keys[i] for i in indexes]
                if label == -1:
                    items.append(
                        {
                            "id": "noise",
                            "title": "Аномалии",
                            "hint": "Сообщения вне плотных групп. Проверьте каждое отдельно.",
                            "words": [],
                            "keys": members,
                            "xyz": [0, 0, 0],
                            "points": xyz[indexes].tolist(),
                        }
                    )
                    continue
                # Сохраняем идентификатор при частичном обновлении словаря.
                candidates = [
                    (
                        len(set(g["keys"]) & set(members))
                        / len(set(g["keys"]) | set(members)),
                        g["id"],
                    )
                    for g in previous
                    if g["id"] != "noise" and g["id"] not in used
                ]
                overlap, gid = max(candidates, default=(0, ""))
                if overlap < 0.4:
                    gid = hashlib.sha256(
                        (mode + "".join(members)).encode()
                    ).hexdigest()[:12]
                used.add(gid)
                items.append(
                    dict(
                        id=gid,
                        keys=members,
                        coordinates=dict(zip(members, xyz[indexes].tolist())),
                        xyz=xyz[indexes].mean(axis=0).tolist(),
                        **describe([templates[k] for k in members]),
                    )
                )
            groups[mode] = items
        self.last, self.groups = (keys, config), groups
        self.metrics = dict(
            metrics,
            total_ms=round((time.perf_counter() - start) * 1000),
            encoded=len(new),
            model_version=self.prefix[:-1],
            config=config,
        )
        return groups, self.metrics

    def refresh(self):
        stamp = int(time.time() * 1000)
        # Частоты сохраняются отдельно от уникальных шаблонов.
        data = db.query(
            """SELECT key, any(text) AS sample, service, level, intDiv({end:UInt64}-ts,30000) AS bucket,
                    count() AS n, min(ts) AS first, max(ts) AS last
                    FROM logs FINAL WHERE ts > {start:UInt64} AND ts <= {end:UInt64}
                    AND level != 'INFO' GROUP BY key, service, level, bucket FORMAT JSONEachRow""",
            {"start": stamp - 3600000, "end": stamp},
        )
        top, excluded = select_templates(data)
        config = db.settings()
        days = config.pop("days")
        important = config.pop("important_services")
        groups, metrics = self.analyze(
            {r["key"]: r["sample"] for r in data if r["key"] in top}, config
        )
        buckets = [
            [
                r["key"],
                r["service"],
                r["level"],
                int(r["bucket"]),
                int(r["n"]),
                int(r["first"]),
                int(r["last"]),
            ]
            for r in data
            if r["key"] in top
        ]
        db.save(
            {
                "stamp": stamp,
                "groups": groups,
                "buckets": buckets,
                "metrics": metrics,
                "omitted": sum(r[-1] for r in excluded),
                "excluded": excluded,
                "important_services": important,
                "scoring_version": 2,
            },
            days,
        )


def run():
    analyzer = Analyzer()
    while True:
        try:
            analyzer.refresh()
            time.sleep(db.REFRESH)
        except Exception as error:
            print("Analysis failed:", type(error).__name__, flush=True)
            try:
                db.bus.set("error", type(error).__name__)
            except db.redis.RedisError:
                print("Cannot update analysis status", flush=True)
            time.sleep(5)


if __name__ == "__main__":
    run()
