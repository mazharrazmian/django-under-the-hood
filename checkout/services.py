"""
Pure domain service layer for NexusStore checkout (Chapters 3.4 & 5.5).
Zero HttpRequest/HttpResponse awareness so services can run identically from
HTTP views, management commands, background tasks, and unit tests.
"""
import asyncio
from dataclasses import dataclass
import uuid

from checkout.models import Order, OrderAuditLog
from django.db import transaction


class OrderStateError(Exception):
    """Raised when an order cannot transition to the requested state."""


@dataclass(frozen=True)
class PaymentReceipt:
    order_id: int
    transaction_id: str
    amount_cents: int


def process_order_payment(
    *, order_id: int, user_id: int, idempotency_key: uuid.UUID
) -> PaymentReceipt:
    """
    Atomically validates and marks a customer's PENDING order as PAID (Chapter 3.4 & 5.5).
    """
    with transaction.atomic():
        try:
            order = Order.objects.select_for_update().get(id=order_id, user_id=user_id)
        except Order.DoesNotExist as exc:
            raise OrderStateError(f"Order #{order_id} not found for user.") from exc

        # Idempotent replay if the exact same key already paid this order
        if order.status == Order.Status.PAID and order.idempotency_key == idempotency_key:
            return PaymentReceipt(
                order_id=order.id,
                transaction_id=f"txn_{idempotency_key.hex[:12]}",
                amount_cents=order.total_cents,
            )

        if order.status != Order.Status.PENDING:
            raise OrderStateError(
                f"Order {order.sku} cannot be paid from status '{order.status}'."
            )

        order.status = Order.Status.PAID
        order.idempotency_key = idempotency_key
        order.save(update_fields=["status", "idempotency_key", "updated_at"])

        # Explicit audit log inside the same atomic transaction (safer than implicit signals!)
        OrderAuditLog.objects.create(
            order_sku=order.sku,
            event="ORDER_PAID",
            detail=f"Captured {order.total_cents} cents (key={idempotency_key})",
        )

    return PaymentReceipt(
        order_id=order.id,
        transaction_id=f"txn_{idempotency_key.hex[:12]}",
        amount_cents=order.total_cents,
    )


async def fetch_fedex_rate(postal_code: str) -> dict:
    """Simulated async external carrier lookup (Chapter 3.5)."""
    await asyncio.sleep(0.01)
    return {"carrier": "FedEx", "postal_code": postal_code, "rate_cents": 1299}


async def fetch_ups_rate(postal_code: str) -> dict:
    """Simulated async external carrier lookup (Chapter 3.5)."""
    await asyncio.sleep(0.01)
    return {"carrier": "UPS", "postal_code": postal_code, "rate_cents": 1150}
