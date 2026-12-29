"""
Signal receivers for checkout domain events (Chapter 5.5).
Demonstrates the Observer pattern via `post_save` and highlights why explicit
domain services are preferred for business mutations.
"""
from checkout.models import Order, OrderAuditLog
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=Order, dispatch_uid="checkout.audit_order_creation")
def record_order_created_audit(sender, instance: Order, created: bool, **kwargs) -> None:
    """
    Fires only when a brand-new Order row is inserted via `Model.save()`.
    Note: Does NOT fire on `Order.objects.bulk_create()` or `QuerySet.update()`,
    which is one of the primary reasons Chapter 5 recommends explicit service layers
    for critical business workflows.
    """
    if created:
        OrderAuditLog.objects.create(
            order_sku=instance.sku,
            event="ORDER_CREATED",
            detail=f"Initial status={instance.status}, total_cents={instance.total_cents}",
        )
