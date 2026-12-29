"""
Chapter 12.4: Versioned Cache Keys, O(1) Namespace Invalidation, and
Vary-Safe `@cache_page` HTTP Response Caching in NexusStore.
"""
from catalog.models import Product
from django.core.cache import cache
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import cache_page
from django.views.decorators.vary import vary_on_headers

CATALOG_VERSION_KEY = "nexus:catalog:version"


def get_catalog_cache_version() -> int:
    """Returns current catalog generation counter (initializing to 1 if absent)."""
    version = cache.get(CATALOG_VERSION_KEY)
    if version is None:
        cache.set(CATALOG_VERSION_KEY, 1, timeout=None)
        return 1
    return int(version)


def bump_catalog_cache_version() -> int:
    """
    Invalidates ALL cached catalog pages/queries in O(1) time without scanning
    or deleting thousands of individual cache keys!
    """
    try:
        return cache.incr(CATALOG_VERSION_KEY)
    except ValueError:
        cache.set(CATALOG_VERSION_KEY, 2, timeout=None)
        return 2


def get_cached_active_catalog(region: str = "US") -> list[dict]:
    """Caches serialized active catalog rows under the active generation version."""
    version = get_catalog_cache_version()
    key = f"nexus:catalog:active:{region}"
    cached = cache.get(key, version=version)
    if cached is not None:
        return cached

    rows = [
        {
            "sku": p.sku,
            "title": p.title,
            "price_cents": p.price_cents,
            "currency": p.currency,
        }
        for p in Product.objects.active().order_by("sku")
    ]
    cache.set(key, rows, timeout=300, version=version)
    return rows


# CRITICAL ORDERING (see Chapter 3): `@cache_page` MUST wrap `@vary_on_headers`
# so `Vary: X-Store-Region` is already attached to the response when `CacheMiddleware`
# computes and stores the header-aware cache key!
@cache_page(60)
@vary_on_headers("X-Store-Region")
def cached_catalog_summary_view(request: HttpRequest) -> JsonResponse:
    """
    Full-response HTTP caching isolated per `X-Store-Region` header bucket so
    EU and US customers never receive each other's cached regional payload.
    """
    region = getattr(request, "store_region", "US")
    items = [
        {"sku": p.sku, "price_cents": p.price_cents}
        for p in Product.objects.active().order_by("sku")
    ]
    return JsonResponse({"region": region, "count": len(items), "items": items})
