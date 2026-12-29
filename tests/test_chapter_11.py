"""
Automated tests for Chapter 11: Async Views, `request.auser()`, Async ORM
(`aget`, `acreate`, `async for`), `SynchronousOnlyOperation`, Django 6.1's
`django.tasks` (`ImmediateBackend` & `DummyBackend`), and `ch11_async_adapters_and_tasks.py`.
"""
import json
import subprocess
import sys

from catalog.models import Category, Product
from checkout.models import Order, OrderAuditLog
from checkout.tasks import dispatch_order_confirmation_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import SynchronousOnlyOperation
from django.tasks import TaskResultStatus, default_task_backend
from django.test import AsyncClient, TestCase, override_settings

User = get_user_model()


class Chapter11AsyncDjangoAndBackgroundTasksTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(
            username="dana",
            email="dana@nexusstore.dev",
            password="AsyncPassword!2026",
        )
        self.cat = Category.objects.create(name="Tablets", slug="tablets")
        self.product = Product.objects.create(
            category=self.cat,
            sku="TAB-PRO-11",
            title="NexusPad Pro 11",
            slug="nexuspad-pro-11",
            price_cents=89900,
            stock_quantity=10,
        )

    async def test_synchronous_orm_inside_async_context_raises_synchronous_only_operation(self) -> None:
        """
        Proves Django's event-loop guard raises `SynchronousOnlyOperation` if
        blocking ORM methods are invoked directly on the asyncio event loop thread.
        """
        with self.assertRaises(SynchronousOnlyOperation):
            _ = Order.objects.count()

        # Using `acount()` bridges safely via thread-sensitive sync_to_async!
        count = await Order.objects.acount()
        self.assertEqual(count, 0)

    async def test_async_quick_order_view_and_immediate_task_execution(self) -> None:
        async_client = AsyncClient()
        await async_client.aforce_login(self.user)

        res = await async_client.post(
            "/checkout/async-quick-order/",
            data=json.dumps({"product_sku": "TAB-PRO-11", "quantity": 2}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 201, msg=res.content)
        body = res.json()
        self.assertEqual(body["total_cents"], 179800)
        self.assertEqual(body["task_status"], str(TaskResultStatus.SUCCESSFUL))
        self.assertIn(body["order_sku"], body["recent_orders"])

        # ImmediateBackend ran `dispatch_order_confirmation_task` and recorded audit row
        has_audit = await OrderAuditLog.objects.filter(
            order_sku=body["order_sku"],
            event="CONFIRMATION_DISPATCHED",
        ).aexists()
        self.assertTrue(has_audit)

    @override_settings(
        TASKS={
            "default": {
                "BACKEND": "django.tasks.backends.dummy.DummyBackend",
                "QUEUES": ["default", "notifications"],
            }
        }
    )
    def test_dummy_task_backend_records_enqueued_tasks_without_executing(self) -> None:
        default_task_backend.clear()
        order = Order.objects.create(
            sku="NX-2026-77001",
            user=self.user,
            total_cents=89900,
        )
        result = dispatch_order_confirmation_task.using(priority=25).enqueue(
            order_id=order.id,
            customer_email="dana@nexusstore.dev",
        )
        self.assertEqual(result.status, TaskResultStatus.READY)
        self.assertEqual(len(default_task_backend.results), 1)
        # DummyBackend did NOT execute the DB side effect!
        self.assertFalse(
            OrderAuditLog.objects.filter(
                order_sku="NX-2026-77001",
                event="CONFIRMATION_DISPATCHED",
            ).exists()
        )

    def test_standalone_ch11_async_adapters_and_tasks_script(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(
                    settings.BASE_DIR
                    / "under_the_hood/ch11_async_adapters_and_tasks.py"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"ch11_async_adapters_and_tasks.py failed:\n{proc.stdout}\n{proc.stderr}",
        )
