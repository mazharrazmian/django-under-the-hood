"""
Automated tests for Chapter 10: Custom Email/Username Auth Backend, Session
Fixation Rotation, Object-Level Authorization (IDOR Defense), Real CSRF Token
Verification, Security Headers, Password Hashing, and `ch10_sessions_and_csrf.py`.
"""
import subprocess
import sys

from checkout.models import Order
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.test import Client, TestCase

User = get_user_model()


class Chapter10AuthSessionsAndSecurityTests(TestCase):
    def setUp(self) -> None:
        self.alice = User.objects.create_user(
            username="alice",
            email="alice@nexusstore.dev",
            password="StrongPassword!2026",
        )
        self.bob = User.objects.create_user(
            username="bob",
            email="bob@nexusstore.dev",
            password="AnotherPassword!2026",
        )
        self.alice_order = Order.objects.create(
            sku="NX-2026-10001",
            user=self.alice,
            total_cents=12500,
        )
        self.bob_order = Order.objects.create(
            sku="NX-2026-10002",
            user=self.bob,
            total_cents=45000,
        )

    def test_custom_email_or_username_authentication_backend(self) -> None:
        # 1. Authenticate using case-insensitive email address
        user_by_email = authenticate(
            username="ALICE@nexusstore.dev",
            password="StrongPassword!2026",
        )
        self.assertEqual(user_by_email, self.alice)

        # 2. Wrong password or nonexistent account returns None safely
        self.assertIsNone(
            authenticate(username="alice@nexusstore.dev", password="wrong")
        )
        self.assertIsNone(
            authenticate(username="nobody@nexusstore.dev", password="wrong")
        )

    def test_object_level_authorization_blocks_idor_between_customers(self) -> None:
        self.assertTrue(self.alice.has_perm("checkout.view_order", self.alice_order))
        self.assertFalse(self.alice.has_perm("checkout.view_order", self.bob_order))

        self.client.force_login(self.alice)
        own_res = self.client.get(f"/checkout/orders/{self.alice_order.id}/")
        self.assertEqual(own_res.status_code, 200)
        self.assertEqual(own_res.json()["sku"], "NX-2026-10001")
        # Clickjacking protection header attached by XFrameOptionsMiddleware
        self.assertEqual(own_res["X-Frame-Options"], "DENY")

        # Alice attempting to read Bob's order ID receives 403 Forbidden!
        idor_res = self.client.get(f"/checkout/orders/{self.bob_order.id}/")
        self.assertEqual(idor_res.status_code, 403)

    def test_real_csrf_enforcement_on_order_cancellation_post(self) -> None:
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        url = f"/checkout/orders/{self.alice_order.id}/"

        # 1. POST without CSRF token is rejected with 403 Forbidden
        blocked = csrf_client.post(url)
        self.assertEqual(blocked.status_code, 403)

        # 2. Mint a valid CSRF cookie + masked token and submit via X-CSRFToken header
        dummy_req = HttpRequest()
        csrf_token = get_token(dummy_req)
        csrf_client.cookies["csrftoken"] = dummy_req.META["CSRF_COOKIE"]

        allowed = csrf_client.post(url, headers={"X-CSRFToken": csrf_token})
        self.assertEqual(allowed.status_code, 200)
        self.alice_order.refresh_from_db()
        self.assertEqual(self.alice_order.status, Order.Status.CANCELLED)

    def test_password_hasher_format_and_verification(self) -> None:
        encoded = make_password("NexusSecret#99")
        self.assertTrue(encoded.startswith("pbkdf2_sha256$"))
        self.assertEqual(len(encoded.split("$")), 4)
        self.assertTrue(check_password("NexusSecret#99", encoded))
        self.assertFalse(check_password("Tampered#99", encoded))

    def test_standalone_ch10_sessions_and_csrf_script(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(settings.BASE_DIR / "under_the_hood/ch10_sessions_and_csrf.py"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"ch10_sessions_and_csrf.py failed:\n{proc.stdout}\n{proc.stderr}",
        )
