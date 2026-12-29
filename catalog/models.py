"""
Catalog domain models, abstract base classes, and chainable QuerySet managers (Chapter 5).
"""
from decimal import Decimal

from django.db import models


class TimestampedModel(models.Model):
    """
    Abstract base model (Chapter 5.3).
    ModelBase.__new__ copies declared fields onto concrete subclasses without
    creating a separate database table for TimestampedModel itself.
    """
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Category(TimestampedModel):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "catalog_categories"
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ProductQuerySet(models.QuerySet):
    """
    Custom chainable QuerySet (Chapter 5.4).
    Exposing domain predicates on a QuerySet (and converting via .as_manager())
    ensures every predicate can be chained in any order:
        Product.objects.active().in_stock().for_category("laptops")
    """

    def active(self) -> "ProductQuerySet":
        return self.filter(is_active=True, category__is_active=True)

    def in_stock(self) -> "ProductQuerySet":
        return self.filter(stock_quantity__gt=0)

    def for_category(self, category_slug: str) -> "ProductQuerySet":
        return self.filter(category__slug=category_slug)

    def within_budget(self, max_cents: int) -> "ProductQuerySet":
        return self.filter(price_cents__lte=max_cents)


class Product(TimestampedModel):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    sku = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=160, unique=True)
    price_cents = models.PositiveIntegerField(
        help_text="Price stored in minor currency units (cents) to avoid float rounding."
    )
    currency = models.CharField(
        max_length=3,
        default="USD",
        db_default="USD",
        help_text="ISO 4217 currency code with database-level DEFAULT for zero-downtime deploys.",
    )
    stock_quantity = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    # Dynamically generates a Manager subclass delegating all ProductQuerySet methods
    objects = ProductQuerySet.as_manager()

    class Meta:
        db_table = "catalog_products"
        ordering = ["title"]
        indexes = [
            models.Index(fields=["category", "is_active"], name="idx_prod_cat_active"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price_cents__gt=0),
                name="chk_product_price_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.sku})"

    @property
    def price_dollars(self) -> Decimal:
        return (Decimal(self.price_cents) / Decimal("100")).quantize(Decimal("0.01"))
