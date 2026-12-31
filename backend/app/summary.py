from collections import Counter, defaultdict
from math import exp, log1p


def summarize(snapshot, mode="semantic", minutes=15, service="", level=""):
    now = snapshot["stamp"]
    span = minutes * 60000
    by_key = defaultdict(list)
    services = set()
    for key, svc, severity, bucket, n, first, last in snapshot["buckets"]:
        services.add(svc)
        if (
            last <= now - span
            or (service and svc != service)
            or (level and level != severity)
        ):
            continue
        by_key[key].append((svc, severity, n, first, last))

    omitted = critical_outside = 0
    for svc, severity, bucket, n in snapshot.get("excluded", []):
        services.add(svc)
        if (
            bucket >= minutes * 2
            or (service and svc != service)
            or (level and level != severity)
        ):
            continue
        omitted += n
        if severity == "CRITICAL":
            critical_outside += n
    legacy = "excluded" not in snapshot
    important = set(snapshot.get("important_services", ["payment", "database", "auth"]))
    # Use whole 30-second source buckets. Legacy snapshots keep their old scoring.
    stride = max(1, (minutes * 2 + 29) // 30)
    steps = 30 if legacy else (minutes * 2 + stride - 1) // stride
    result = []
    for group in snapshot["groups"][mode]:
        rows = [r for key in group["keys"] for r in by_key[key]]
        if not rows:
            continue
        levels, affected = Counter(), Counter()
        trend = [0] * steps
        for svc, severity, n, first, last in rows:
            levels[severity] += n
            affected[svc] += n
            if legacy:
                index = max(0, min(29, int(30 * (last - now + span) / span)))
            else:
                index = steps - 1 - (now - last) // (30000 * stride)
            trend[index] += n
        count = sum(trend)
        first = min(r[3] for r in rows)
        last = max(r[4] for r in rows)
        width = min(4, steps // 2)
        recent, prior = sum(trend[-width:]), sum(trend[-2 * width : -width])
        growth = max(0, min(1, (recent - prior) / (prior + 5)))
        weight = 1 if important & affected.keys() else 0.5
        severity = (
            levels["CRITICAL"] + 0.58 * levels["ERROR"] + 0.19 * levels["WARN"]
        ) / count
        freshness = 0.32 + 0.68 * exp(-(now - last) / 300000)
        contributions = {
            "severity": 50 * severity,
            "frequency": 18 * min(1, log1p(count) / 7),
            "growth": 10 * growth,
            "service": 8 * weight,
            "critical": 14 * bool(levels["CRITICAL"]),
        }
        factors = {name: points * freshness for name, points in contributions.items()}
        score = round(sum(factors.values()))
        priority = 1 if score >= 68 else 2 if score >= 48 else 3 if score >= 39 else 4
        item = {k: v for k, v in group.items() if k not in ("keys", "coordinates")}
        if group["id"] == "noise":
            item["points"] = [
                p for p, k in zip(group["points"], group["keys"]) if k in by_key
            ][:120]
        result.append(
            dict(
                **item,
                count=count,
                levels=levels,
                services=dict(affected.most_common()),
                trend=trend,
                first=first,
                last=last,
                score=score,
                factors=factors,
                rate_comparison={
                    "recent": recent,
                    "previous": prior,
                    "seconds": minutes * 8 if legacy else width * stride * 30,
                },
                priority=priority,
                growth=round(growth, 2),
            )
        )
    result.sort(key=lambda c: -c["score"])
    return {
        "stamp": now,
        "clusters": [r for r in result if r["id"] != "noise"],
        "anomalies": next((r for r in result if r["id"] == "noise"), None),
        "services": sorted(services),
        "metrics": snapshot["metrics"],
        "omitted": snapshot["omitted"] if legacy else omitted,
        "coverage_known": not legacy,
        "critical_outside": None if legacy else critical_outside,
        "critical_events": None
        if legacy
        else critical_outside + sum(r["levels"].get("CRITICAL", 0) for r in result),
        "important_services": sorted(important),
    }
