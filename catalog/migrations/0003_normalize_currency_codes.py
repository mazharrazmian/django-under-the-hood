"""
Chapter 7.4: Custom reversible data migration using historical `apps.get_model()`
instead of direct model imports.
"""
from django.db import migrations
from django.db.models.functions import Upper


def normalize_currencies_forwards(apps, schema_editor) -> None:
    """
    CRITICAL RULE: Always look up the historical model from `apps.get_model()`
    reconstructed at THIS point in the migration graph—never `from catalog.models import Product`,
    which reflects future columns that may not exist in the database yet!
    """
    Product = apps.get_model("catalog", "Product")
    db_alias = schema_editor.connection.alias
    Product.objects.using(db_alias).exclude(currency=Upper("currency")).update(
        currency=Upper("currency")
    )


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0002_product_currency"),
    ]

    operations = [
        migrations.RunPython(
            code=normalize_currencies_forwards,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
