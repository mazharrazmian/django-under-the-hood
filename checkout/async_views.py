"""
Chapter 11.1 & 11.3: Native Asynchronous Views using `request.auser()`,
async ORM methods (`aget`, `acreate`, `async for`), and `Task.aenqueue()`.
"""
import json

from catalog.models import Product
from checkout.models import Order
from checkout.tasks import dispatch_order_confirmation_task
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from nexus_store.decorators import require_methods


@csrf_exempt
@require_methods(["POST"])
async def async_quick_order_view(request: HttpRequest) -> JsonResponse:
    """
    Asynchronous checkout endpoint avoiding SynchronousOnlyOperation by using:
    1. `await request.auser()` instead of synchronous `request.user` attribute evaluation.
    2. `await Product.objects.aget(...)` & `await Order.objects.acreate(...)`.
    3. `await dispatch_order_confirmation_task.aenqueue(...)` via `django.tasks`.
    """
    user = await request.auser()
    if not user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    product_sku = payload.get("product_sku", "")
    quantity = int(payload.get("quantity", 1))

    try:
        product = await Product.objects.aget(sku=product_sku, is_active=True)
    except Product.DoesNotExist:
        return JsonResponse({"error": "Product not found."}, status=404)

    order_count = await Order.objects.acount()
    new_sku = f"NX-2026-{order_count + 50001:05d}"

    order = await Order.objects.acreate(
        sku=new_sku,
        user=user,
        total_cents=product.price_cents * quantity,
    )

    # Offload confirmation delivery to Django 6.1's `django.tasks` backend
    task_result = await dispatch_order_confirmation_task.aenqueue(
        order_id=order.id,
        customer_email=user.email or "customer@nexusstore.dev",
    )

    recent_skus: list[str] = []
    async for existing in Order.objects.filter(user=user).order_by("-id")[:3]:
        recent_skus.append(existing.sku)

    return JsonResponse(
        {
            "order_id": order.id,
            "order_sku": order.sku,
            "total_cents": order.total_cents,
            "task_id": task_result.id,
            "task_status": str(task_result.status),
            "recent_orders": recent_skus,
        },
        status=201,
    )
