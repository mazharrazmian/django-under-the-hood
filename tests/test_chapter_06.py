"""
Automated tests for Chapter 6: QuerySets, Lazy Evaluation, N+1 Solutions
(including Django 6.1 `fetch_mode`), Q/F Expressions, Subqueries, and Window Functions.
"""
import subprocess
import sys

from catalog.models import Category, Product
from catalog.queries import (
    annotate_categories_with_cheapest_sku,
    get_active_products_joined,
    get_categories_with_in_stock_products,
    get_products_with_peer_fetch_mode,
    get_strict_products_blocking_implicit_io,
    rank_products_by_price_per_category,
    reserve_product_stock_atomically,
    search_catalog,
)
from django.conf import settings
from django.core.exceptions import FieldFetchBlocked
from django.test import TestCase


class Chapter06QuerySetsAndCompilationTests(TestCase):
    def setUp(self) -> None:
        self.laptops = Category.objects.create(name="Laptops", slug="laptops")
        self.monitors = Category.objects.create(name="Monitors", slug="monitors")
        self.audio = Category.objects.create(name="Audio", slug="audio")

        self.lap_pro = Product.objects.create(
            category=self.laptops,
            sku="LAP-14",
            title="NexusBook Pro 14",
            slug="nexusbook-pro-14",
            price_cents=199900,
            stock_quantity=10,
        )
        self.lap_max = Product.objects.create(
            category=self.laptops,
            sku="LAP-16",
            title="NexusBook Max 16",
            slug="nexusbook-max-16",
            price_cents=289900,
            stock_quantity=4,
        )
        self.mon_27 = Product.objects.create(
            category=self.monitors,
            sku="MON-27",
            title="NexusView 27 5K",
            slug="nexusview-27-5k",
            price_cents=149900,
            stock_quantity=6,
        )
        self.headphones = Product.objects.create(
            category=self.audio,
            sku="AUD-01",
            title="NexusPods Studio",
            slug="nexuspods-studio",
            price_cents=34900,
            stock_quantity=0,  # Out of stock
        )

    def test_lazy_evaluation_and_result_cache(self) -> None:
        with self.assertNumQueries(0):
            qs = Product.objects.active().in_stock().order_by("-price_cents")

        # First iteration hits the database once and populates _result_cache
        with self.assertNumQueries(1):
            first = [p.sku for p in qs]

        # Second iteration reuses _result_cache (0 queries!)
        with self.assertNumQueries(0):
            second = [p.sku for p in qs]
            self.assertEqual(len(qs), 3)

        self.assertEqual(first, ["LAP-16", "LAP-14", "MON-27"])
        self.assertEqual(first, second)

    def test_select_related_and_prefetch_related_eliminate_n_plus_1(self) -> None:
        # select_related -> 1 SQL JOIN query across all products
        with self.assertNumQueries(1):
            joined = get_active_products_joined()
            self.assertEqual(len(joined), 4)

        # prefetch_related -> 2 SQL queries (1 categories + 1 WHERE category_id IN (...))
        with self.assertNumQueries(2):
            grouped = get_categories_with_in_stock_products()
            by_name = {item["category"]: item["skus"] for item in grouped}
            self.assertEqual(by_name["Laptops"], ["LAP-14", "LAP-16"])
            self.assertEqual(by_name["Audio"], [])

    def test_django_61_fetch_modes_peers_and_raise(self) -> None:
        # Classic FETCH_ONE causes true N+1 (1 products query + 4 per-row category queries = 5,
        # even querying category_id=1 twice because Django has no global identity map!)
        with self.assertNumQueries(5):
            _ = [(p.sku, p.category.name) for p in Product.objects.filter(is_active=True)]

        # Django 6.1 FETCH_PEERS reduces N+1 to exactly 2 queries automatically!
        with self.assertNumQueries(2):
            peer_pairs = get_products_with_peer_fetch_mode()
            self.assertEqual(len(peer_pairs), 4)

        # Django 6.1 FETCH_RAISE blocks accidental lazy database queries
        strict_products = list(get_strict_products_blocking_implicit_io())
        with self.assertRaises(FieldFetchBlocked):
            _ = strict_products[0].category

    def test_atomic_f_expression_q_search_subquery_and_window_rank(self) -> None:
        # 1. Atomic F() stock reservation
        self.assertTrue(
            reserve_product_stock_atomically(product_id=self.lap_max.id, quantity=4)
        )
        # Second reservation fails cleanly because stock is now 0
        self.assertFalse(
            reserve_product_stock_atomically(product_id=self.lap_max.id, quantity=1)
        )
        self.lap_max.refresh_from_db()
        self.assertEqual(self.lap_max.stock_quantity, 0)

        # 2. Q() boolean search
        results = list(search_catalog("nexusbook", max_price_cents=250000))
        self.assertEqual(results, [self.lap_pro])

        # 3. Correlated Subquery + OuterRef
        annotated_cats = {
            c.slug: c.cheapest_sku for c in annotate_categories_with_cheapest_sku()
        }
        self.assertEqual(annotated_cats["laptops"], "LAP-14")
        self.assertEqual(annotated_cats["monitors"], "MON-27")

        # 4. Window function DenseRank partitioned by category
        ranked = {
            p.sku: p.price_rank for p in rank_products_by_price_per_category()
        }
        self.assertEqual(ranked["LAP-16"], 1)
        self.assertEqual(ranked["LAP-14"], 2)
        self.assertEqual(ranked["MON-27"], 1)

    def test_standalone_ch06_lazy_queryset_script(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(settings.BASE_DIR / "under_the_hood/ch06_lazy_queryset.py")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"ch06_lazy_queryset.py failed:\n{proc.stdout}\n{proc.stderr}",
        )
