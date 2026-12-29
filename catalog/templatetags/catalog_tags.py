"""
Chapter 9.4: Custom DTL Filters, `simple_tag`, and `inclusion_tag`.
"""
from decimal import Decimal

from catalog.models import Product
from django import template

register = template.Library()

CURRENCY_SYMBOLS = {
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}


@register.filter(name="cents_to_money")
def cents_to_money(cents: int | None, currency: str = "USD") -> str:
    """Formats minor-unit integer cents into a display price (`199900` -> `$1,999.00`)."""
    if cents is None:
        return "$0.00"
    symbol = CURRENCY_SYMBOLS.get(currency.upper(), f"{currency.upper()} ")
    amount = (Decimal(int(cents)) / Decimal("100")).quantize(Decimal("0.01"))
    return f"{symbol}{amount:,.2f}"


@register.simple_tag(takes_context=True)
def region_shipping_banner(context: template.Context) -> str:
    """Reads `STORE_REGION` from RequestContext to return a localized shipping note."""
    region = context.get("STORE_REGION", "US")
    return f"Free express fulfillment in region: {region}"


@register.inclusion_tag("catalog/_stock_badge.html")
def stock_badge(product: Product) -> dict[str, str | bool | int]:
    """Renders a reusable stock badge partial template with isolated sub-context."""
    return {
        "in_stock": product.stock_quantity > 0,
        "quantity": product.stock_quantity,
    }
