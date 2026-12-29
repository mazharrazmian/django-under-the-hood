"""
Automated tests for Chapter 7: MigrationLoader, MigrationGraph, ProjectState
reconstruction, MigrationAutodetector, RunPython historical models, and our
standalone pure-Python migration engine (`ch07_migration_engine.py`).
"""
import importlib
import subprocess
import sys

from catalog.models import Category, Product
from django.apps import apps as global_apps
from django.conf import settings
from django.db import connection, models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ProjectState
from django.test import TestCase

mig_0003 = importlib.import_module("catalog.migrations.0003_normalize_currency_codes")


class Chapter07MigrationsInternalsTests(TestCase):
    def test_project_state_time_travel_across_migration_graph(self) -> None:
        """
        Verifies that Django reconstructs historical model states purely from the
        MigrationGraph without querying live database tables.
        """
        loader = MigrationLoader(connection, ignore_no_migrations=True)

        state_at_0001 = loader.project_state(("catalog", "0001_initial"))
        product_0001 = state_at_0001.models[("catalog", "product")]
        self.assertNotIn("currency", product_0001.fields)

        state_at_0002 = loader.project_state(("catalog", "0002_product_currency"))
        product_0002 = state_at_0002.models[("catalog", "product")]
        self.assertIn("currency", product_0002.fields)
        self.assertEqual(product_0002.fields["currency"].db_default, "USD")

    def test_real_django_autodetector_diffs_project_states(self) -> None:
        """
        Programmatically runs Django's MigrationAutodetector between two ProjectState
        snapshots to show how `makemigrations` synthesizes AddField operations.
        """
        from_state = ProjectState.from_apps(global_apps)
        to_state = from_state.clone()

        # Simulate adding a `weight_grams` field to Product's ModelState in memory
        to_state.models[("catalog", "product")].fields["weight_grams"] = (
            models.PositiveIntegerField(default=0, db_default=0)
        )

        autodetector = MigrationAutodetector(from_state, to_state)
        changes = autodetector._detect_changes()
        self.assertIn("catalog", changes)
        generated_ops = changes["catalog"][0].operations
        self.assertEqual(len(generated_ops), 1)
        self.assertEqual(generated_ops[0].__class__.__name__, "AddField")
        self.assertEqual(generated_ops[0].name, "weight_grams")

    def test_runpython_normalizes_lowercase_currency_codes(self) -> None:
        cat = Category.objects.create(name="Cables", slug="cables")
        prod = Product.objects.create(
            category=cat,
            sku="CAB-USB4",
            title="USB4 Pro Cable",
            slug="usb4-pro-cable",
            price_cents=2900,
            currency="eur",
        )

        editor = connection.schema_editor()
        mig_0003.normalize_currencies_forwards(global_apps, editor)

        prod.refresh_from_db()
        self.assertEqual(prod.currency, "EUR")

    def test_standalone_ch07_migration_engine_script(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(settings.BASE_DIR / "under_the_hood/ch07_migration_engine.py"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"ch07_migration_engine.py failed:\n{proc.stdout}\n{proc.stderr}",
        )
