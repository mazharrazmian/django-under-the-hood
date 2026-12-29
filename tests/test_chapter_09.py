"""
Automated tests for Chapter 9: DTL Lexer/Parser AST, Context Processors &
RequestContext, Auto-Escaping XSS protection, Custom Filters/Tags, and
Django 6.1 Native Template Partials (`template.html#partial_name`).
"""
import subprocess
import sys

from catalog.models import Category, Product
from django.conf import settings
from django.test import TestCase


class Chapter09TemplateEngineAndPartialsTests(TestCase):
    def setUp(self) -> None:
        self.cat = Category.objects.create(name="Monitors", slug="monitors")
        self.p1 = Product.objects.create(
            category=self.cat,
            sku="MON-5K",
            title='Studio Display <27">',
            slug="studio-display-27",
            price_cents=159900,
            currency="USD",
            stock_quantity=7,
        )
        self.p2 = Product.objects.create(
            category=self.cat,
            sku="MON-OLED",
            title="Pro OLED 32",
            slug="pro-oled-32",
            price_cents=249900,
            currency="EUR",
            stock_quantity=0,
        )

    def test_full_storefront_extends_context_processor_tags_and_autoescaping(self) -> None:
        res = self.client.get(
            "/catalog/storefront/", headers={"X-Store-Region": "DE"}
        )
        self.assertEqual(res.status_code, 200)
        html = res.content.decode("utf-8")

        # 1. Template inheritance + storefront_metadata context processor
        self.assertIn("<title>Catalog — NexusStore</title>", html)
        self.assertIn('data-region="DE"', html)

        # 2. simple_tag reading RequestContext
        self.assertIn("Free express fulfillment in region: DE", html)

        # 3. Auto-escaping of `<27">` in product title
        self.assertIn("Studio Display &lt;27&quot;&gt;", html)

        # 4. Custom `cents_to_money` filter and `stock_badge` inclusion_tag
        self.assertIn("$1,599.00", html)
        self.assertIn("€2,499.00", html)
        self.assertIn("In Stock (7)", html)
        self.assertIn("Sold Out", html)

    def test_django_61_native_template_partial_fragment_rendering(self) -> None:
        """
        Verifies `catalog/storefront.html#product_card` renders ONLY the
        `<article class="product-card">` fragment without the outer `<html>` shell!
        """
        res = self.client.get("/catalog/storefront/?card_sku=MON-5K")
        self.assertEqual(res.status_code, 200)
        fragment = res.content.decode("utf-8").strip()

        self.assertNotIn("<!DOCTYPE html>", fragment)
        self.assertTrue(fragment.startswith('<article class="product-card"'))
        self.assertIn('data-sku="MON-5K"', fragment)
        self.assertIn("$1,599.00", fragment)

    def test_standalone_ch09_template_engine_script(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(settings.BASE_DIR / "under_the_hood/ch09_template_engine.py"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"ch09_template_engine.py failed:\n{proc.stdout}\n{proc.stderr}",
        )
