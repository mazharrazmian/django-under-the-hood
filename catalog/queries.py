"""
Chapter 6: Production QuerySet Optimization & Analytical SQL in Django 6.1.

Covers:
1. Solving N+1 queries with `select_related`, `prefetch_related(Prefetch(...))`,
   and Django 6.1's `QuerySet.fetch_mode(models.FETCH_PEERS / models.FETCH_RAISE)`.
2. Atomic race-free stock updates via `F()` expressions.
3. Boolean search trees with `Q()`, correlated `Subquery`/`OuterRef`, and `Window` functions.
"""
from catalog.models import Category, Product
from django.db import models
from django.db.models import F, OuterRef, Prefetch, Q, Subquery, Window
from django.db.models.functions import DenseRank


def get_active_products_joined() -> list[dict]:
    """
    Uses `select_related("category")` to emit a single SQL INNER JOIN for a
    forward ForeignKey (`Product -> Category`).
    """
    qs = Product.objects.active().select_related("category")
    return [
        {"sku": p.sku, "title": p.title, "category_name": p.category.name}
        for p in qs
    ]


def get_categories_with_in_stock_products() -> list[dict]:
    """
    Uses `prefetch_related` with a custom `Prefetch` object to fetch reverse
    `Category -> products` in exactly 2 SQL queries and stitch them in Python memory.
    """
    in_stock_prefetch = Prefetch(
        "products",
        queryset=Product.objects.active().in_stock().order_by("price_cents"),
        to_attr="available_products",
    )
    categories = Category.objects.filter(is_active=True).prefetch_related(
        in_stock_prefetch
    )
    return [
        {
            "category": cat.name,
            "skus": [p.sku for p in cat.available_products],
        }
        for cat in categories
    ]


def get_products_with_peer_fetch_mode() -> list[tuple[str, str]]:
    """
    Django 6.1 `fetch_mode(models.FETCH_PEERS)`:
    When an unfetched `p.category` relation is accessed on the first loop iteration,
    Django automatically batch-fetches `Category` rows for ALL peer `Product`
    instances from that QuerySet in one query (2 queries total instead of N+1!).
    """
    products = Product.objects.filter(is_active=True).fetch_mode(models.FETCH_PEERS)
    return [(p.sku, p.category.name) for p in products]


def get_strict_products_blocking_implicit_io():
    """
    Django 6.1 `fetch_mode(models.FETCH_RAISE)`:
    Raises `django.core.exceptions.FieldFetchBlocked` if templates or serializers
    accidentally touch an unfetched relation or deferred field.
    """
    return Product.objects.filter(is_active=True).fetch_mode(models.FETCH_RAISE)


def reserve_product_stock_atomically(*, product_id: int, quantity: int) -> bool:
    """
    Uses an `F()` expression inside a conditional `UPDATE` to decrement inventory
    directly inside the database engine without read-modify-write race conditions:
        UPDATE catalog_products
        SET stock_quantity = stock_quantity - :qty
        WHERE id = :id AND stock_quantity >= :qty
    """
    updated_rows = Product.objects.filter(
        id=product_id,
        stock_quantity__gte=quantity,
    ).update(stock_quantity=F("stock_quantity") - quantity)
    return updated_rows == 1


def search_catalog(query_text: str, max_price_cents: int | None = None):
    """Combines `Q()` boolean OR/AND predicates dynamically."""
    predicate = Q(is_active=True) & (
        Q(title__icontains=query_text) | Q(sku__iexact=query_text)
    )
    if max_price_cents is not None:
        predicate &= Q(price_cents__lte=max_price_cents)
    return Product.objects.filter(predicate).order_by("price_cents")


def annotate_categories_with_cheapest_sku():
    """Correlated `Subquery` + `OuterRef` returning each category's lowest-priced SKU."""
    cheapest_product_sq = (
        Product.objects.filter(category=OuterRef("pk"), is_active=True)
        .order_by("price_cents", "id")
        .values("sku")[:1]
    )
    return Category.objects.filter(is_active=True).annotate(
        cheapest_sku=Subquery(cheapest_product_sq)
    )


def rank_products_by_price_per_category():
    """SQL `Window` function (`DENSE_RANK() OVER (PARTITION BY category_id ORDER BY price_cents DESC)`)."""
    return Product.objects.filter(is_active=True).annotate(
        price_rank=Window(
            expression=DenseRank(),
            partition_by=[F("category_id")],
            order_by=F("price_cents").desc(),
        )
    )
