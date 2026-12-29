"""Custom OrderSKU path converter from Chapter 2.3."""
from dataclasses import dataclass

from django.urls import register_converter


@dataclass(frozen=True)
class OrderSKU:
    year: int
    sequence: int

    def __str__(self) -> str:
        return f"NX-{self.year}-{self.sequence:05d}"


class OrderSKUConverter:
    regex = r"NX-[0-9]{4}-[0-9]{5}"

    def to_python(self, value: str) -> OrderSKU:
        _, year_str, seq_str = value.split("-")
        return OrderSKU(year=int(year_str), sequence=int(seq_str))

    def to_url(self, value: OrderSKU | str) -> str:
        if isinstance(value, OrderSKU):
            return f"NX-{value.year}-{value.sequence:05d}"
        return str(value)


register_converter(OrderSKUConverter, "sku")
