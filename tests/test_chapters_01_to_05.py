"""
End-to-end test suite verifying all code examples from Chapters 1 through 5
against Django 6.1 and Python 3.12+.
"""
import json
import subprocess
import sys
import uuid

from catalog.converters import OrderSKU
from catalog.models import Category, Product
from checkout.models import CartItem, CartSession, Order, OrderAuditLog, OrderLineItem
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models.query_utils import DeferredAttribute
from django.db.models.signals import post_delete
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.test import AsyncClient, RequestFactory, TestCase
from django.urls import reverse
from django.views import View
from nexus_store.mixins import AuditLogMixin, VendorRequiredMixin

User = get_user_model()


class Chapter01And02LifecycleTests(TestCase):
    def test_storefront_health_and_region_middleware(self) -> None:
        response = self.client.get("/health/", headers={"X-Store-Region": "EU"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"NexusStore API Online")
        self.assertEqual(response["X-Served-Region"], "EU")

    def test_streaming_csv_export(self) -> None:
        response = self.client.get("/exports/orders.csv")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.streaming)
        body = b"".join(response.streaming_content).decode("utf-8")
        self.assertIn("order_id,total", body)
        self.assertIn("1001,49.99", body)

    def test_custom_order_sku_path_converter_resolve_and_reverse(self) -> None:
        url = reverse("order-by-sku", kwargs={"order_sku": OrderSKU(2026, 419)})
        self.assertEqual(url, "/orders/by-sku/NX-2026-00419/")

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"sku": "NX-2026-00419", "year": 2026, "sequence": 419},
        )


class Chapter03DecoratorsAndServicesTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username="alice", password="secret")
        self.order = Order.objects.create(
            sku="NX-2026-00101",
            user=self.user,
            total_cents=8900,
        )

    def test_require_methods_returns_405_with_allow_header(self) -> None:
        response = self.client.get("/checkout/submit/")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "POST")

    def test_require_idempotency_key_validation(self) -> None:
        missing = self.client.post("/checkout/submit/")
        self.assertEqual(missing.status_code, 400)

        invalid = self.client.post(
            "/checkout/submit/", headers={"Idempotency-Key": "not-a-uuid"}
        )
        self.assertEqual(invalid.status_code, 400)

        valid_key = str(uuid.uuid4())
        ok = self.client.post(
            "/checkout/submit/", headers={"Idempotency-Key": valid_key}
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["idempotency_key"], valid_key)

    def test_capture_payment_service_and_idempotent_replay(self) -> None:
        self.client.force_login(self.user)
        idem_key = str(uuid.uuid4())
        url = f"/checkout/orders/{self.order.id}/capture/"

        first = self.client.post(url, headers={"Idempotency-Key": idem_key})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["amount_cents"], 8900)

        # Replay with the same idempotency key succeeds without double-charging
        replay = self.client.post(url, headers={"Idempotency-Key": idem_key})
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["transaction_id"], first.json()["transaction_id"])

        # Replay with a DIFFERENT idempotency key on an already-PAID order returns 409
        conflict = self.client.post(
            url, headers={"Idempotency-Key": str(uuid.uuid4())}
        )
        self.assertEqual(conflict.status_code, 409)

    async def test_async_shipping_quotes_and_async_middleware(self) -> None:
        async_client = AsyncClient()
        response = await async_client.get(
            "/checkout/shipping-quotes/?postal_code=94107",
            headers={"X-Store-Region": "APAC"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Served-Region"], "APAC")
        payload = response.json()
        self.assertEqual(payload["postal_code"], "94107")
        self.assertEqual(len(payload["quotes"]), 2)


class Chapter04ClassBasedViewsTests(TestCase):
    def setUp(self) -> None:
        self.laptops = Category.objects.create(name="Laptops", slug="laptops")
        self.p1 = Product.objects.create(
            category=self.laptops,
            sku="LAP-PRO-14",
            title="NexusBook Pro 14",
            slug="nexusbook-pro-14",
            price_cents=199900,
            stock_quantity=5,
        )
        Product.objects.create(
            category=self.laptops,
            sku="LAP-AIR-13",
            title="NexusBook Air 13",
            slug="nexusbook-air-13",
            price_cents=119900,
            stock_quantity=0,
        )

    def test_cbv_list_and_detail_views_with_region_mixin(self) -> None:
        res_list = self.client.get(
            "/catalog/products/?category=laptops&in_stock=true",
            headers={"X-Store-Region": "UK"},
        )
        self.assertEqual(res_list.status_code, 200)
        body = res_list.json()
        self.assertEqual(body["region"], "UK")
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["results"][0]["sku"], "LAP-PRO-14")

        res_detail = self.client.get(f"/catalog/products/{self.p1.slug}/")
        self.assertEqual(res_detail.status_code, 200)
        self.assertEqual(res_detail.json()["price_dollars"], "1999.00")

    def test_cbv_create_view(self) -> None:
        res_create = self.client.post(
            "/catalog/products/create/",
            data=json.dumps(
                {
                    "category_slug": "laptops",
                    "sku": "LAP-MAX-16",
                    "title": "NexusBook Max 16",
                    "slug": "nexusbook-max-16",
                    "price_cents": 279900,
                    "stock_quantity": 3,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(res_create.status_code, 201)
        self.assertTrue(Product.objects.filter(sku="LAP-MAX-16").exists())

    def test_vendor_required_and_audit_log_mixins_mro(self) -> None:
        class DummyVendorView(VendorRequiredMixin, AuditLogMixin, View):
            audit_action = "create_product"

            def post(self, request: HttpRequest) -> HttpResponse:
                return HttpResponse("created", status=201)

        view_fn = DummyVendorView.as_view()
        rf = RequestFactory()
        regular_user = User.objects.create_user(username="buyer", password="pw")

        req_denied = rf.post("/vendor/products/")
        req_denied.user = regular_user
        with self.assertRaises(PermissionDenied):
            view_fn(req_denied)

        regular_user.is_vendor = True  # type: ignore[attr-defined]
        req_allowed = rf.post("/vendor/products/")
        req_allowed.user = regular_user
        res = view_fn(req_allowed)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res["X-Audit-Action"], "create_product")


class Chapter05ModelsMetaclassesAndSignalsTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username="bob", password="secret")
        self.category = Category.objects.create(name="Accessories", slug="accessories")
        self.product = Product.objects.create(
            category=self.category,
            sku="ACC-DOCK-01",
            title="Thunderbolt 5 Dock",
            slug="thunderbolt-5-dock",
            price_cents=29900,
            stock_quantity=12,
        )

    def test_metaclass_options_descriptors_and_manager_descriptor(self) -> None:
        # 1. _meta Options inspection
        self.assertEqual(Product._meta.db_table, "catalog_products")
        price_field = Product._meta.get_field("price_cents")
        self.assertEqual(price_field.attname, "price_cents")

        # 2. Class attribute is a DeferredAttribute descriptor; instance holds raw str
        self.assertIsInstance(Product.__dict__["title"], DeferredAttribute)
        self.assertEqual(self.product.__dict__["title"], "Thunderbolt 5 Dock")

        # 3. ManagerDescriptor blocks instance.objects access
        with self.assertRaises(AttributeError):
            _ = self.product.objects

    def test_custom_queryset_as_manager_chaining(self) -> None:
        matches = (
            Product.objects.active()
            .in_stock()
            .for_category("accessories")
            .within_budget(30000)
        )
        self.assertEqual(list(matches), [self.product])

    def test_composite_primary_key_and_db_cascade_vs_signals(self) -> None:
        order = Order.objects.create(
            sku="NX-2026-00999",
            user=self.user,
            total_cents=59800,
        )
        # post_save signal recorded ORDER_CREATED automatically
        self.assertTrue(
            OrderAuditLog.objects.filter(
                order_sku="NX-2026-00999", event="ORDER_CREATED"
            ).exists()
        )

        # Native CompositePrimaryKey on OrderLineItem
        line = OrderLineItem.objects.create(
            order=order,
            product=self.product,
            quantity=2,
            unit_price_cents=29900,
        )
        self.assertEqual(line.pk, (order.id, self.product.id))
        fetched_line = OrderLineItem.objects.get(pk=(order.id, self.product.id))
        self.assertEqual(fetched_line.subtotal_cents, 59800)

        # Verify Django 6.1 on_delete=models.DB_CASCADE on CartSession -> CartItem
        # deletes child items natively in SQL WITHOUT firing Python post_delete signals!
        cart = CartSession.objects.create(session_token="cart_tok_991")
        CartItem.objects.create(cart=cart, product_sku="ACC-DOCK-01", quantity=2)

        deleted_signal_calls: list[int] = []

        def cart_item_deleted_receiver(sender, instance, **kwargs):
            deleted_signal_calls.append(instance.id)

        post_delete.connect(cart_item_deleted_receiver, sender=CartItem)
        try:
            cart.delete()
        finally:
            post_delete.disconnect(cart_item_deleted_receiver, sender=CartItem)

        self.assertEqual(CartItem.objects.count(), 0)
        self.assertEqual(deleted_signal_calls, [])


class StandaloneUnderTheHoodScriptsTests(TestCase):
    """Executes every standalone script in `under_the_hood/` to verify clean execution."""

    def test_all_under_the_hood_scripts_execute(self) -> None:
        scripts = [
            "under_the_hood/ch01_raw_wsgi.py",
            "under_the_hood/ch01_raw_asgi.py",
            "under_the_hood/ch02_raw_router.py",
            "under_the_hood/ch02_raw_middleware.py",
            "under_the_hood/ch03_raw_decorators.py",
            "under_the_hood/ch04_raw_cbv.py",
            "under_the_hood/ch05_mini_orm.py",
            "under_the_hood/ch05_raw_signals.py",
        ]
        for rel_path in scripts:
            with self.subTest(script=rel_path):
                proc = subprocess.run(
                    [sys.executable, str(settings.BASE_DIR / rel_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    msg=f"{rel_path} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                )
