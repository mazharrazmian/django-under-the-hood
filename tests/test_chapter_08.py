"""
Automated tests for Chapter 8: Forms, Bound/Unbound states, 5-Stage Validation,
ModelForm.save(commit=False), Dynamic FormSets (ManagementForm), and our
standalone pure-Python form engine (`ch08_form_engine.py`).
"""
import subprocess
import sys

from catalog.forms import ProductModelForm
from catalog.models import Category
from checkout.models import CartItem
from django.conf import settings
from django.test import TestCase


class Chapter08FormsValidationAndFormsetsTests(TestCase):
    def setUp(self) -> None:
        self.category = Category.objects.create(name="Keyboards", slug="keyboards")

    def test_unbound_vs_bound_states_and_modelform_save_commit_false(self) -> None:
        # 1. Unbound form (`data=None`) is never valid and has empty errors
        unbound = ProductModelForm()
        self.assertFalse(unbound.is_bound)
        self.assertFalse(unbound.is_valid())
        self.assertEqual(unbound.errors, {})

        # 2. Cross-field rule in clean(): active product < 50 cents rejected
        too_cheap = ProductModelForm(
            data={
                "category": self.category.id,
                "sku": " kbd-pro-01 ",
                "title": "NexusKey Mechanical",
                "slug": "nexuskey-mechanical",
                "price_cents": 25,
                "currency": "usd",
                "stock_quantity": 10,
                "is_active": True,
            }
        )
        self.assertFalse(too_cheap.is_valid())
        self.assertIn("price_cents", too_cheap.errors)

        # 3. Valid submission + save(commit=False) before persisting to DB
        valid_form = ProductModelForm(
            data={
                "category": self.category.id,
                "sku": " kbd-pro-01 ",
                "title": "NexusKey Mechanical",
                "slug": "nexuskey-mechanical",
                "price_cents": 14900,
                "currency": "eur",
                "stock_quantity": 15,
                "is_active": True,
            }
        )
        self.assertTrue(valid_form.is_valid(), msg=valid_form.errors)
        unsaved_product = valid_form.save(commit=False)
        self.assertIsNone(unsaved_product.pk)
        self.assertEqual(unsaved_product.sku, "KBD-PRO-01")
        self.assertEqual(unsaved_product.currency, "EUR")
        unsaved_product.save()
        self.assertIsNotNone(unsaved_product.pk)

    def test_dynamic_cart_formset_management_form_and_duplicate_sku_guard(self) -> None:
        url = "/checkout/carts/tok_8821/items/"

        # 1. Reject duplicate SKUs across dynamic rows via BaseCartItemFormSet.clean()
        dup_res = self.client.post(
            url,
            data={
                "items-TOTAL_FORMS": "2",
                "items-INITIAL_FORMS": "0",
                "items-MIN_NUM_FORMS": "1",
                "items-MAX_NUM_FORMS": "1000",
                "items-0-product_sku": "kbd-pro-01",
                "items-0-quantity": "1",
                "items-1-product_sku": "KBD-PRO-01",
                "items-1-quantity": "2",
            },
        )
        self.assertEqual(dup_res.status_code, 400)
        self.assertIn("Duplicate product SKU", dup_res.json()["non_form_errors"][0])

        # 2. Valid 3-row FormSet payload where row 2 is marked for DELETE
        ok_res = self.client.post(
            url,
            data={
                "items-TOTAL_FORMS": "3",
                "items-INITIAL_FORMS": "0",
                "items-MIN_NUM_FORMS": "1",
                "items-MAX_NUM_FORMS": "1000",
                "items-0-product_sku": "kbd-pro-01",
                "items-0-quantity": "2",
                "items-1-product_sku": "lap-pro-14",
                "items-1-quantity": "1",
                "items-2-product_sku": "old-cable-99",
                "items-2-quantity": "1",
                "items-2-DELETE": "on",
            },
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertEqual(
            ok_res.json()["items"],
            [
                {"product_sku": "KBD-PRO-01", "quantity": 2},
                {"product_sku": "LAP-PRO-14", "quantity": 1},
            ],
        )
        self.assertEqual(CartItem.objects.count(), 2)

    def test_standalone_ch08_form_engine_script(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(settings.BASE_DIR / "under_the_hood/ch08_form_engine.py"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"ch08_form_engine.py failed:\n{proc.stdout}\n{proc.stderr}",
        )
