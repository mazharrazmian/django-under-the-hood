"""
Chapter 9.3: Custom Context Processor injecting global storefront metadata
into every RequestContext.
"""
from django.http import HttpRequest


def storefront_metadata(request: HttpRequest) -> dict[str, str]:
    """
    Exposes `STORE_NAME` and `STORE_REGION` (populated by StoreRegionMiddleware)
    across all templates rendered via `django.shortcuts.render()` / `RequestContext`.
    """
    return {
        "STORE_NAME": "NexusStore",
        "STORE_REGION": getattr(request, "store_region", "US"),
    }
