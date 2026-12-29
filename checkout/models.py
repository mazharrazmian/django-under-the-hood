"""
Checkout models demonstrating Django 6.1 ORM internals (Chapter 5):
- Custom QuerySet/Manager chaining (`OrderQuerySet.as_manager()`)
- Native Composite Primary Keys (`models.CompositePrimaryKey`)
- Database-level cascading deletes (`on_delete=models.DB_CASCADE`) vs Python-level `CASCADE`
"""
from catalog.models import Product
from django.conf import settings
from django.db import models


class OrderQuerySet(models.QuerySet):
    def pending(self) -> "OrderQuerySet":
        return self.filter(status=Order.Status.PENDING)

    def paid(self) -> "OrderQuerySet":
        return self.filter(status=Order.Status.PAID)

    def for_customer(self, user_id: int) -> "OrderQuerySet":
        return self.filter(user_id=user_id)


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PAID = "PAID", "Paid"
        CANCELLED = "CANCELLED", "Cancelled"

    sku = models.CharField(max_length=20, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    status = models.CharField(
        max_length=16,
        choices=Status,
        default=Status.PENDING,
    )
    total_cents = models.PositiveIntegerField(default=0)
    idempotency_key = models.UUIDField(null=True, blank=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = OrderQuerySet.as_manager()

    class Meta:
        db_table = "checkout_orders"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Order {self.sku} [{self.status}]"


class OrderLineItem(models.Model):
    """
    Demonstrates Django's native `CompositePrimaryKey("order", "product")` (Chapter 5):
    Identifies a line item naturally by `(order_id, product_id)` without a
    surrogate auto-increment column.
    """
    pk = models.CompositePrimaryKey("order", "product")
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="order_lines",
    )
    quantity = models.PositiveIntegerField(default=1)
    unit_price_cents = models.PositiveIntegerField()

    class Meta:
        db_table = "checkout_order_lines"

    @property
    def subtotal_cents(self) -> int:
        return self.quantity * self.unit_price_cents


class CartSession(models.Model):
    """Anonymous or authenticated shopping cart root record (Chapter 5)."""
    session_token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "checkout_cart_sessions"


class CartItem(models.Model):
    """
    Demonstrates Django 6.1's database-level `on_delete=models.DB_CASCADE` (Chapter 5):
    - Emits native SQL `ON DELETE CASCADE` in the schema DDL instead of loading
      child rows into Python's `Collector` memory graph.
    - Note: Django 6.1 enforces uniform `on_delete` chains (`fields.E323` / `models.E050`),
      and Python `pre_delete` / `post_delete` signals do NOT fire for DB-cascaded rows.
    """
    cart = models.ForeignKey(
        CartSession,
        on_delete=models.DB_CASCADE,
        related_name="items",
    )
    product_sku = models.CharField(max_length=32)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "checkout_cart_items"


class OrderAuditLog(models.Model):
    """Audit trail populated when an Order is created or transitions state (Chapter 5.5)."""
    order_sku = models.CharField(max_length=20, db_index=True)
    event = models.CharField(max_length=64)
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "checkout_order_audit_logs"
        ordering = ["id"]
