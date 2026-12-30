from app.summary import summarize
from app.worker import select_templates


def test_rare_critical_and_excluded():
    data = [
        dict(key=str(i), n=40, level="WARN", service="api", bucket=0)
        for i in range(1500)
    ]
    data.append(dict(key="rare", n=1, level="CRITICAL", service="billing", bucket=0))
    top, excluded = select_templates(data)
    assert len(top) == 1500 and "rare" in top
    assert excluded == [["api", "WARN", 0, 40]]


def test_equal_intervals_and_filters():
    stamp = 9_000_000
    rows = [
        ["k", "billing", "ERROR", i, 1, stamp - i * 30000, stamp - i * 30000]
        for i in range(120)
    ]
    rows.append(["n", "billing", "CRITICAL", 0, 2, stamp, stamp])
    data = dict(
        stamp=stamp,
        groups={
            "semantic": [
                {"id": "k", "keys": ["k"]},
                {"id": "noise", "keys": ["n"], "points": [[1, 2, 3]]},
            ]
        },
        buckets=rows,
        important_services=[],
        metrics={},
        omitted=21,
        excluded=[
            ["billing", "CRITICAL", 0, 3],
            ["billing", "WARN", 10, 8],
            ["db", "WARN", 1, 10],
        ],
    )
    for minutes in (5, 15, 30, 60):
        view = summarize(data, minutes=minutes, service="billing")
        group = view["clusters"][0]
        assert group["count"] == minutes * 2 and len(set(group["trend"])) == 1
        assert group["growth"] == 0
        assert view["omitted"] == (3 if minutes == 5 else 11)
        assert view["critical_events"] == 5 and view["critical_outside"] == 3
        assert view["anomalies"]["count"] == 2
    assert summarize(data, level="ERROR")["omitted"] == 0
    before = summarize(data)["clusters"][0]["score"]
    data["important_services"] = ["billing"]
    assert summarize(data)["clusters"][0]["score"] == before + 4
    del data["excluded"]
    legacy = summarize(data)
    assert not legacy["coverage_known"] and legacy["critical_events"] is None
