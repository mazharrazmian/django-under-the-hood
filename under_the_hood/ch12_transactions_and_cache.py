"""
Chapter 12.2: Deconstructing Django's `TestCase` Nested SAVEPOINT Rollbacks
and Vary-Aware HTTP `@cache_page` + O(1) Versioned Cache Invalidation.
"""
from collections.abc import Callable
import hashlib
import sqlite3
import time
from typing import Any


# --- Part 1: Rebuilding `django.test.TestCase` Savepoint Isolation ---
class MiniTransactionalTestRunner:
    """
    Demonstrates how `django.test.TestCase` executes hundreds of DB tests per
    second without `DELETE FROM` table truncation:
    1. Opens an outer transaction + `SAVEPOINT cls_setup` after `setUpTestData()`.
    2. Wraps each `test_*` method inside `SAVEPOINT test_case`, rolling back to
       `cls_setup` in microseconds when the test finishes!
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        # isolation_level=None lets us issue explicit BEGIN / SAVEPOINT SQL directly
        self.conn = conn

    def run_test_class(
        self,
        setup_class_data: Callable[[sqlite3.Connection], None],
        tests: list[Callable[[sqlite3.Connection], None]],
    ) -> int:
        self.conn.execute("BEGIN;")
        try:
            setup_class_data(self.conn)
            self.conn.execute("SAVEPOINT cls_setup;")

            passed = 0
            for idx, test_fn in enumerate(tests):
                sp_name = f"test_sp_{idx}"
                self.conn.execute(f"SAVEPOINT {sp_name};")
                try:
                    test_fn(self.conn)
                    passed += 1
                finally:
                    # Instantaneous in-memory B-tree rollback—zero table scans!
                    self.conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name};")
                    self.conn.execute(f"RELEASE SAVEPOINT {sp_name};")
            return passed
        finally:
            self.conn.execute("ROLLBACK;")


# --- Part 2: Rebuilding `@cache_page` with `Vary` Header Key Hashing ---
class MiniCacheBackend:
    """TTL key-value store mirroring `django.core.cache`."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, Any]] = {}

    def get(self, key: str, default: Any = None) -> Any:
        entry = self._store.get(key)
        if entry is None:
            return default
        expires_at, val = entry
        if time.monotonic() > expires_at:
            del self._store[key]
            return default
        return val

    def set(self, key: str, value: Any, timeout: int = 60) -> None:
        self._store[key] = (time.monotonic() + timeout, value)

    def incr(self, key: str) -> int:
        current = int(self.get(key, 1)) + 1
        self.set(key, current, timeout=86400)
        return current


def mini_cache_page(cache: MiniCacheBackend, timeout: int, vary_headers: tuple[str, ...] = ()) -> Callable:
    """
    Rebuilds Django's two-phase `CacheMiddleware` key derivation:
    1. Header map key (`views.decorators.cache.cache_header.<path_hash>`) records
       which `Vary` request headers the response depends on.
    2. Page payload key (`views.decorators.cache.cache_page.<path_hash>.<vary_hash>`)
       isolates cached responses per region/language/cookie bucket!
    """

    def decorator(view_func: Callable) -> Callable:
        def wrapper(request: dict[str, Any]) -> dict[str, Any]:
            if request.get("method", "GET") not in ("GET", "HEAD"):
                return view_func(request)

            path_hash = hashlib.md5(request["path"].encode("utf-8")).hexdigest()
            req_headers = request.get("headers", {})
            vary_fingerprint = "|".join(
                f"{h.lower()}={req_headers.get(h, '')}" for h in vary_headers
            )
            vary_hash = hashlib.md5(vary_fingerprint.encode("utf-8")).hexdigest()
            cache_key = f"cache_page:{path_hash}:{vary_hash}"

            cached_response = cache.get(cache_key)
            if cached_response is not None:
                return {**cached_response, "x_cache": "HIT"}

            response = view_func(request)
            if response.get("status", 200) == 200:
                cache.set(cache_key, response, timeout=timeout)
            return {**response, "x_cache": "MISS"}

        return wrapper

    return decorator


def _self_test() -> None:
    # 1. Verify Nested SAVEPOINT Test Isolation
    raw_conn = sqlite3.connect(":memory:", isolation_level=None)
    raw_conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, sku TEXT);")
    runner = MiniTransactionalTestRunner(raw_conn)

    def seed_once(db: sqlite3.Connection) -> None:
        db.execute("INSERT INTO orders (sku) VALUES ('NX-SEED-01');")

    def test_insert_mutates(db: sqlite3.Connection) -> None:
        db.execute("INSERT INTO orders (sku) VALUES ('NX-TEMP-99');")
        count = db.execute("SELECT COUNT(*) FROM orders;").fetchone()[0]
        assert count == 2

    def test_previous_mutation_rolled_back(db: sqlite3.Connection) -> None:
        # Sees NX-SEED-01 from setUpTestData, but NOT NX-TEMP-99 from test 1!
        rows = [r[0] for r in db.execute("SELECT sku FROM orders;").fetchall()]
        assert rows == ["NX-SEED-01"]

    assert runner.run_test_class(seed_once, [test_insert_mutates, test_previous_mutation_rolled_back]) == 2
    # After class teardown, outer transaction rolled back completely (0 rows!)
    assert raw_conn.execute("SELECT COUNT(*) FROM orders;").fetchone()[0] == 0

    # 2. Verify Vary-aware @cache_page prevents cross-region cache poisoning
    cache = MiniCacheBackend()
    db_hits = 0

    @mini_cache_page(cache, timeout=60, vary_headers=("X-Store-Region",))
    def regional_catalog(req: dict[str, Any]) -> dict[str, Any]:
        nonlocal db_hits
        db_hits += 1
        region = req.get("headers", {}).get("X-Store-Region", "US")
        return {"status": 200, "region": region}

    r_us_1 = regional_catalog({"method": "GET", "path": "/catalog/", "headers": {"X-Store-Region": "US"}})
    r_us_2 = regional_catalog({"method": "GET", "path": "/catalog/", "headers": {"X-Store-Region": "US"}})
    r_eu_1 = regional_catalog({"method": "GET", "path": "/catalog/", "headers": {"X-Store-Region": "EU"}})

    assert r_us_1["x_cache"] == "MISS" and r_us_2["x_cache"] == "HIT"
    assert r_eu_1["x_cache"] == "MISS" and r_eu_1["region"] == "EU"
    assert db_hits == 2
    print("[Ch12 Testing & Cache] Verified Nested SAVEPOINT Rollbacks and Vary-Aware Cache Keys!")


if __name__ == "__main__":
    _self_test()
