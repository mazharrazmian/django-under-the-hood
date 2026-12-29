"""
Catalog views across Chapters 2, 4, and 5:
- Function-Based Views using typed path converters (Chapter 2)
- Class-Based Views with reusable JSON/Region mixins (Chapter 4)
"""
import json

from catalog.converters import OrderSKU
from catalog.models import Category, Product
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import DetailView, ListView


def product_detail(request: HttpRequest, category: str, product_id: int) -> JsonResponse:
    """Chapter 2.1 FBV matching products/<slug:category>/<int:product_id>/."""
    product = Product.objects.filter(id=product_id, category__slug=category).first()
    if product is not None:
        return JsonResponse(
            {
                "id": product.id,
                "sku": product.sku,
                "title": product.title,
                "category": category,
                "price_cents": product.price_cents,
                "in_stock": product.stock_quantity > 0,
            }
        )
    return JsonResponse(
        {
            "id": product_id,
            "category": category,
            "resolved": True,
        }
    )


def order_by_sku(request: HttpRequest, order_sku: OrderSKU) -> JsonResponse:
    """Chapter 2.3 FBV receiving a strongly typed OrderSKU from OrderSKUConverter."""
    return JsonResponse(
        {
            "sku": str(order_sku),
            "year": order_sku.year,
            "sequence": order_sku.sequence,
        }
    )


class StoreRegionContextMixin:
    """
    Chapter 4 Mixin: Cooperatively injects the store region attached by
    StoreRegionMiddleware via Python's Method Resolution Order (super()).
    """

    def get_store_region(self) -> str:
        return getattr(self.request, "store_region", "US")


class ProductListView(StoreRegionContextMixin, ListView):
    """Chapter 4 & 5 Generic ListView returning JSON catalog listings."""
    model = Product

    def get_queryset(self):
        qs = Product.objects.active().select_related("category")
        category_slug = self.request.GET.get("category")
        if category_slug:
            qs = qs.for_category(category_slug)
        if self.request.GET.get("in_stock") == "true":
            qs = qs.in_stock()
        return qs

    def render_to_response(self, context, **response_kwargs) -> JsonResponse:
        products = [
            {
                "id": p.id,
                "sku": p.sku,
                "title": p.title,
                "category": p.category.slug,
                "price_cents": p.price_cents,
                "stock_quantity": p.stock_quantity,
            }
            for p in context["object_list"]
        ]
        return JsonResponse(
            {
                "region": self.get_store_region(),
                "count": len(products),
                "results": products,
            }
        )


class ProductDetailView(StoreRegionContextMixin, DetailView):
    """Chapter 4 Generic DetailView resolved by product slug."""
    model = Product
    slug_url_kwarg = "slug"

    def get_queryset(self):
        return Product.objects.active().select_related("category")

    def render_to_response(self, context, **response_kwargs) -> JsonResponse:
        p: Product = context["object"]
        return JsonResponse(
            {
                "region": self.get_store_region(),
                "id": p.id,
                "sku": p.sku,
                "title": p.title,
                "slug": p.slug,
                "category": p.category.slug,
                "price_cents": p.price_cents,
                "price_dollars": str(p.price_dollars),
                "stock_quantity": p.stock_quantity,
            }
        )


@method_decorator(csrf_exempt, name="dispatch")
class ProductCreateView(View):
    """
    Chapter 4 Base View subclass demonstrating method_decorator on dispatch()
    and explicit HTTP verb handlers (post()).
    """

    def post(self, request: HttpRequest) -> JsonResponse:
        payload = json.loads(request.body.decode("utf-8") or "{}")
        category = get_object_or_404(Category, slug=payload.get("category_slug", ""))
        product = Product.objects.create(
            category=category,
            sku=payload["sku"],
            title=payload["title"],
            slug=payload["slug"],
            price_cents=int(payload["price_cents"]),
            stock_quantity=int(payload.get("stock_quantity", 0)),
        )
        return JsonResponse(
            {"id": product.id, "sku": product.sku, "title": product.title},
            status=201,
        )


def storefront_page(request: HttpRequest) -> HttpResponse:
    """
    Chapter 9.5: Renders the full HTML storefront via `catalog/storefront.html`,
    or renders ONLY the `product_card` partial (`catalog/storefront.html#product_card`)
    when an HTMX/fragment request passes `?card_sku=...`.
    """
    card_sku = request.GET.get("card_sku")
    if card_sku:
        product = get_object_or_404(Product.objects.active(), sku=card_sku)
        return render(
            request,
            "catalog/storefront.html#product_card",
            {"product": product},
        )

    products = Product.objects.active().select_related("category")
    return render(
        request,
        "catalog/storefront.html",
        {"products": products},
    )
