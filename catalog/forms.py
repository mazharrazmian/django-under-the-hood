"""
Chapter 8.3: Production ModelForm for NexusStore catalog management.
Demonstrates field-level `clean_<fieldname>()`, cross-field `clean()`,
and `ModelForm.save(commit=False)` internals.
"""
from catalog.models import Product
from django import forms
from django.core.exceptions import ValidationError


class ProductModelForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "category",
            "sku",
            "title",
            "slug",
            "price_cents",
            "currency",
            "stock_quantity",
            "is_active",
        ]

    def clean_sku(self) -> str:
        sku = self.cleaned_data["sku"].strip().upper()
        if len(sku) < 4:
            raise ValidationError("Product SKU must be at least 4 characters long.")
        return sku

    def clean_currency(self) -> str:
        currency = self.cleaned_data["currency"].strip().upper()
        allowed = {"USD", "EUR", "GBP"}
        if currency not in allowed:
            raise ValidationError(f"Unsupported currency '{currency}'.")
        return currency

    def clean(self) -> dict:
        cleaned = super().clean()
        is_active = cleaned.get("is_active")
        price_cents = cleaned.get("price_cents")
        if is_active and price_cents is not None and price_cents < 50:
            self.add_error(
                "price_cents",
                "Active products must be priced at 50 cents or higher.",
            )
        return cleaned
