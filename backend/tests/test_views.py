from concurrent.futures import ThreadPoolExecutor
from time import sleep

from app.views import CurrentViews


def test_parallel_filters():
    views = CurrentViews()
    calls = []

    def fetch(name):
        def build(stamp, error):
            calls.append(name)
            sleep(0.01)
            return "42", name.encode()

        return views.read(("semantic", 15, name, ""), lambda: ("42", None), build)

    names = ["api", "db", "auth", ""] * 8
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(fetch, names)) == [n.encode() for n in names]
    assert sorted(calls) == sorted(set(names))


def test_cache_bounds_and_snapshot_race():
    cache = CurrentViews(capacity=2, budget=6)

    def get(name, actual="1"):
        return cache.read(
            name, lambda: ("1", None), lambda stamp, error: (actual, name.encode())
        )

    for name in ("a", "b", "a", "c"):
        get(name)
    assert [k[-1] for k in cache.bodies] == ["a", "c"]
    get("123456")
    assert len(cache.bodies) == 1 and cache.used == 6
    get("oversize")
    get("late", "2")
    assert [k[-1] for k in cache.bodies] == ["123456"]


def test_one_decoded_snapshot_per_generation():
    cache = CurrentViews()
    calls = []

    def load(stamp):
        calls.append(stamp)
        return {"stamp": stamp}

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(lambda _: cache.current("1", lambda: load(1)), range(12))
        )
    assert calls == [1]
    assert all(snapshot is results[0] for snapshot in results)
    assert cache.current("2", lambda: load(3))["stamp"] == 3
    assert cache.snapshot is None
    cache.current("3", lambda: {"stamp": 3, "buckets": [None] * 50001})
    assert cache.snapshot is None
    cache.current(None, lambda: load(4))
    assert calls == [1, 3, 4]
