"""Root URL configuration for NexusStore (Chapters 1–4)."""
import catalog.converters  # noqa: F401 — Registers custom 'sku' converter
from catalog import views as catalog_views
from django.contrib import admin
from django.urls import include, path
from nexus_store import views as core_views

urlpatterns = [
    path("admin/", admin.site.urls),
    # Chapter 1: Storefront health & StreamingHttpResponse CSV export
    path("health/", core_views.storefront_health, name="storefront-health"),
    path("exports/orders.csv", core_views.export_orders_csv, name="export-orders-csv"),
    # Chapter 2: Typed path converters & custom OrderSKUConverter
    path(
        "products/<slug:category>/<int:product_id>/",
        catalog_views.product_detail,
        name="product-detail",
    ),
    path(
        "orders/by-sku/<sku:order_sku>/",
        catalog_views.order_by_sku,
        name="order-by-sku",
    ),
    # Chapter 4 & 5: Catalog CBVs and Checkout endpoints
    path("catalog/", include("catalog.urls")),
    path("checkout/", include("checkout.urls")),
]
