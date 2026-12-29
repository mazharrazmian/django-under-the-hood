"""
Chapter 11.4: Built-in Django 6.1 Background Tasks (`django.tasks`).

Important Serialization Rule: Always pass primitive JSON-serializable identifiers
(`order_id: int`, `customer_email: str`) into `@task` functions—never pass live
ORM model instances, which cannot be serialized cleanly across external workers
and may hold stale state!
"""
from checkout.models import Order, OrderAuditLog
from django.tasks import task


@task(queue_name="notifications", priority=10)
def dispatch_order_confirmation_task(order_id: int, customer_email: str) -> dict:
    """
    Background task recording fulfillment notification dispatch for an Order.
    """
    order = Order.objects.get(id=order_id)
    OrderAuditLog.objects.create(
        order_sku=order.sku,
        event="CONFIRMATION_DISPATCHED",
        detail=f"Sent confirmation for {order.sku} to {customer_email}",
    )
    return {
        "order_sku": order.sku,
        "recipient": customer_email,
        "dispatched": True,
    }
