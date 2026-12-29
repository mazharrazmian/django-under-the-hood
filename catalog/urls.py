from catalog import caching, views
from django.urls import path

app_name = "catalog"

urlpatterns = [
    path("storefront/", views.storefront_page, name="storefront"),
    path("summary-cached/", caching.cached_catalog_summary_view, name="summary-cached"),
    path("products/", views.ProductListView.as_view(), name="product-list"),
    path("products/create/", views.ProductCreateView.as_view(), name="product-create"),
    path("products/<slug:slug>/", views.ProductDetailView.as_view(), name="product-by-slug"),
]
