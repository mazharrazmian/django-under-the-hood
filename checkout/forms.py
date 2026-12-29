"""
Chapter 8.4: Dynamic Formsets in NexusStore Checkout.
Demonstrates how `ManagementForm` (`form-TOTAL_FORMS`, `form-INITIAL_FORMS`)
and `BaseFormSet.clean()` validate and coordinate multiple dynamic cart items
submitted in a single HTTP POST request.
"""
from django import forms
from django.core.exceptions import ValidationError


class CartItemForm(forms.Form):
    product_sku = forms.CharField(max_length=32)
    quantity = forms.IntegerField(min_value=1, max_value=99)

    def clean_product_sku(self) -> str:
        return self.cleaned_data["product_sku"].strip().upper()


class BaseCartItemFormSet(forms.BaseFormSet):
    def clean(self) -> None:
        """
        Cross-form validation across all non-deleted forms in the FormSet:
        prevents submitting duplicate SKU rows in the same cart update payload.
        """
        if any(self.errors):
            # Skip cross-form checks if any individual form already failed validation
            return

        seen_skus: set[str] = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            sku = form.cleaned_data["product_sku"]
            if sku in seen_skus:
                raise ValidationError(
                    f"Duplicate product SKU '{sku}' in cart submission; combine quantities instead."
                )
            seen_skus.add(sku)


CartItemFormSet = forms.formset_factory(
    CartItemForm,
    formset=BaseCartItemFormSet,
    extra=0,
    min_num=1,
    validate_min=True,
    can_delete=True,
)
