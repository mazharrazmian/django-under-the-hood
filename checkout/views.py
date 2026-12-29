"""
Checkout views from Chapter 3 (sync & async FBVs with decorators and thin services).
"""
import asyncio

from checkout.forms import CartItemFormSet
from checkout.models import CartItem, CartSession, Order
from checkout.services import (
    OrderStateError,
    fetch_fedex_rate,
    fetch_ups_rate,
    process_order_payment,
)
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from nexus_store.decorators import require_idempotency_key, require_methods


@csrf_exempt
@login_required
@require_POST
def create_checkout_session(request: HttpRequest) -> JsonResponse:
    """Chapter 3.1 stacked built-in decorators."""
    return JsonResponse({"status": "session_created", "user_id": request.user.id})


@csrf_exempt
@require_methods(["POST"])
@require_idempotency_key
def submit_order(request: HttpRequest) -> JsonResponse:
    """Chapter 3.2 stacked custom decorators."""
    return JsonResponse(
        {
            "status": "accepted",
            "idempotency_key": str(request.idempotency_key),
        }
    )


@csrf_exempt
@login_required
@require_methods(["POST"])
@require_idempotency_key
def capture_payment_view(request: HttpRequest, order_id: int) -> JsonResponse:
    """Chapter 3.4 thin HTTP boundary delegating to process_order_payment()."""
    try:
        receipt = process_order_payment(
            order_id=order_id,
            user_id=request.user.id,
            idempotency_key=request.idempotency_key,
        )
    except OrderStateError as exc:
        return JsonResponse({"error": str(exc)}, status=409)

    return JsonResponse(
        {
            "order_id": receipt.order_id,
            "transaction_id": receipt.transaction_id,
            "amount_cents": receipt.amount_cents,
        },
        status=200,
    )


async def live_shipping_quotes(request: HttpRequest) -> JsonResponse:
    """Chapter 3.5 asynchronous FBV gathering external carrier rates concurrently."""
    postal_code = request.GET.get("postal_code", "10001")
    fedex_quote, ups_quote = await asyncio.gather(
        fetch_fedex_rate(postal_code),
        fetch_ups_rate(postal_code),
    )
    return JsonResponse(
        {
            "postal_code": postal_code,
            "quotes": [fedex_quote, ups_quote],
        }
    )


@csrf_exempt
@require_methods(["POST"])
def bulk_update_cart_view(request: HttpRequest, session_token: str) -> JsonResponse:
    """
    Chapter 8.4: Processes multiple dynamic cart rows submitted via a single
    `CartItemFormSet` POST payload (backed by `ManagementForm` prefixes).
    """
    formset = CartItemFormSet(request.POST, prefix="items")
    if not formset.is_valid():
        return JsonResponse(
            {
                "errors": formset.errors,
                "non_form_errors": formset.non_form_errors(),
            },
            status=400,
        )

    with transaction.atomic():
        cart, _ = CartSession.objects.get_or_create(session_token=session_token)
        cart.items.all().delete()
        saved_items = []
        for form in formset.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            item = CartItem.objects.create(
                cart=cart,
                product_sku=form.cleaned_data["product_sku"],
                quantity=form.cleaned_data["quantity"],
            )
            saved_items.append(
                {"product_sku": item.product_sku, "quantity": item.quantity}
            )

    return JsonResponse(
        {"session_token": session_token, "items": saved_items},
        status=200,
    )


@login_required
@require_methods(["GET", "POST"])
def order_detail_secure_view(request: HttpRequest, order_id: int) -> JsonResponse:
    """
    Chapter 10.4 & 10.5: Enforces both object-level ownership (`OrderOwnershipBackend`)
    to prevent IDOR and full CSRF verification on state-mutating POST cancellations!
    """
    order = get_object_or_404(Order, id=order_id)
    if not request.user.has_perm("checkout.view_order", order):
        return JsonResponse(
            {"error": "You do not have permission to access this order."},
            status=403,
        )

    if request.method == "POST":
        if not request.user.has_perm("checkout.cancel_order", order):
            return JsonResponse({"error": "Cannot cancel this order."}, status=403)
        order.status = Order.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])

    return JsonResponse(
        {
            "id": order.id,
            "sku": order.sku,
            "status": order.status,
            "total_cents": order.total_cents,
        }
    )
