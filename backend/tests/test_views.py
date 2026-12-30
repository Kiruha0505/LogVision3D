from concurrent.futures import ThreadPoolExecutor
from time import sleep

from app.views import CurrentViews


def test_parallel_filters():
    views = CurrentViews()
    calls = []

    def fetch(name):
        def build(error):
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
            name, lambda: ("1", None), lambda error: (actual, name.encode())
        )

    for name in ("a", "b", "a", "c"):
        get(name)
    assert [k[-1] for k in cache.bodies] == ["a", "c"]
    get("123456")
    assert len(cache.bodies) == 1 and cache.used == 6
    get("oversize")
    get("late", "2")
    assert [k[-1] for k in cache.bodies] == ["123456"]
