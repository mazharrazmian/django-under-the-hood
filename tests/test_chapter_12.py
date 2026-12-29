"""
Automated tests for Chapter 12: `SimpleTestCase` vs `TestCase` (`setUpTestData`
& `captureOnCommitCallbacks`), Vary-Aware `@cache_page`, Versioned Cache Key
Invalidation, Production Settings Hardening, and `ch12_transactions_and_cache.py`.
"""
import importlib
import subprocess
import sys

from catalog.caching import (
    bump_catalog_cache_version,
    get_cached_active_catalog,
)
from catalog.converters import OrderSKU, OrderSKUConverter
from catalog.models import Category, Product
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.test import SimpleTestCase, TestCase
from django.test.testcases import DatabaseOperationForbidden


class Chapter12FastSimpleTests(SimpleTestCase):
    """
    `SimpleTestCase` skips test-database setup/savepoints completely and actively
    blocks accidental ORM queries (`DatabaseOperationForbidden`), running in <1ms!
    """

    def test_pure_domain_converter_and_database_block(self) -> None:
        conv = OrderSKUConverter()
        parsed = conv.to_python("NX-2026-00042")
        self.assertEqual(parsed, OrderSKU(year=2026, sequence=42))

        with self.assertRaises(DatabaseOperationForbidden):
            _ = Product.objects.count()


class Chapter12TransactionsCachingAndProdSettingsTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        """Executes ONCE at the outer class savepoint and rolls back per test method!"""
        cls.cat = Category.objects.create(name="Storage", slug="storage")
        cls.ssd = Product.objects.create(
            category=cls.cat,
            sku="SSD-4TB",
            title="NexusDrive NVMe 4TB",
            slug="nexusdrive-nvme-4tb",
            price_cents=34900,
            stock_quantity=20,
        )

    def setUp(self) -> None:
        cache.clear()

    def test_capture_on_commit_callbacks_inside_savepoint_testcase(self) -> None:
        events: list[str] = []
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            transaction.on_commit(lambda: events.append("COMMITTED_HOOK"))

        self.assertEqual(len(callbacks), 1)
        self.assertEqual(events, ["COMMITTED_HOOK"])

    def test_vary_on_region_cache_page_and_versioned_invalidation(self) -> None:
        # 1. `@vary_on_headers("X-Store-Region")` + `@cache_page(60)`
        with self.assertNumQueries(1):
            us_miss = self.client.get(
                "/catalog/summary-cached/", headers={"X-Store-Region": "US"}
            )
        self.assertEqual(us_miss.status_code, 200)
        self.assertEqual(us_miss.json()["region"], "US")

        # Second US request is a full-page cache HIT (0 database queries!)
        with self.assertNumQueries(0):
            us_hit = self.client.get(
                "/catalog/summary-cached/", headers={"X-Store-Region": "US"}
            )
        self.assertEqual(us_hit.json()["region"], "US")

        # EU request misses the US cache bucket cleanly thanks to `Vary: X-Store-Region`!
        with self.assertNumQueries(1):
            eu_miss = self.client.get(
                "/catalog/summary-cached/", headers={"X-Store-Region": "EU"}
            )
        self.assertEqual(eu_miss.json()["region"], "EU")

        # 2. Versioned data cache + O(1) generation bump invalidation
        with self.assertNumQueries(1):
            v1_rows = get_cached_active_catalog("US")
            self.assertEqual(len(v1_rows), 1)

        with self.assertNumQueries(0):
            _ = get_cached_active_catalog("US")

        Product.objects.create(
            category=self.cat,
            sku="SSD-8TB",
            title="NexusDrive NVMe 8TB",
            slug="nexusdrive-nvme-8tb",
            price_cents=69900,
            stock_quantity=5,
        )
        bump_catalog_cache_version()

        with self.assertNumQueries(1):
            v2_rows = get_cached_active_catalog("US")
            self.assertEqual(len(v2_rows), 2)

    def test_production_settings_hardening_profile(self) -> None:
        prod = importlib.import_module("config.settings_prod")
        self.assertFalse(prod.DEBUG)
        self.assertTrue(prod.SECURE_SSL_REDIRECT)
        self.assertTrue(prod.SESSION_COOKIE_SECURE)
        self.assertTrue(prod.CSRF_COOKIE_SECURE)
        self.assertEqual(prod.SECURE_HSTS_SECONDS, 31_536_000)
        self.assertTrue(prod.DATABASES["default"]["CONN_HEALTH_CHECKS"])

    def test_standalone_ch12_transactions_and_cache_script(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(
                    settings.BASE_DIR
                    / "under_the_hood/ch12_transactions_and_cache.py"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"ch12_transactions_and_cache.py failed:\n{proc.stdout}\n{proc.stderr}",
        )
