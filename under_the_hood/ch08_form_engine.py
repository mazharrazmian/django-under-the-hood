"""
Chapter 8.2: Rebuilding Django's Form Validation & Data-Binding Engine from Scratch.

Exposes:
1. Bound (`data is not None`) vs. Unbound (`data is None`) form state machines.
2. `DeclarativeFieldsMetaclass` sweeping `FormField` instances into `base_fields`.
3. The exact 5-stage validation execution order:
   Stage 1: `field.to_python(raw_value)`      (Type coercion)
   Stage 2: `field.validate(value)`           (Required / structural presence check)
   Stage 3: `field.run_validators(value)`     (Pluggable rule callables, collecting all errors)
   Stage 4: `form.clean_<fieldname>()`        (Form-specific single-field normalization)
   Stage 5: `form.clean()`                    (Cross-field invariant validation & `__all__` errors)
"""
from collections.abc import Callable
import copy
from typing import Any

NON_FIELD_ERRORS = "__all__"
EMPTY_VALUES = (None, "", [], (), {})


class ValidationError(Exception):
    """Mirrors `django.core.exceptions.ValidationError`."""

    def __init__(self, message: str | list[str]) -> None:
        if isinstance(message, list):
            self.messages = list(message)
        else:
            self.messages = [str(message)]
        super().__init__(self.messages)


class FormField:
    """Base form field implementing Stages 1–3 of Django's validation pipeline."""

    def __init__(
        self,
        *,
        required: bool = True,
        initial: Any = None,
        validators: list[Callable[[Any], None]] | None = None,
    ) -> None:
        self.required = required
        self.initial = initial
        self.validators = list(validators or [])

    def to_python(self, value: Any) -> Any:
        """Stage 1: Coerce raw string/input payload into a native Python type."""
        return value

    def validate(self, value: Any) -> None:
        """Stage 2: Enforce field-specific structural rules (such as `required`)."""
        if value in EMPTY_VALUES and self.required:
            raise ValidationError("This field is required.")

    def run_validators(self, value: Any) -> None:
        """Stage 3: Execute every validator callable, collecting ALL failures."""
        if value in EMPTY_VALUES:
            return
        errors: list[str] = []
        for validator in self.validators:
            try:
                validator(value)
            except ValidationError as exc:
                errors.extend(exc.messages)
        if errors:
            raise ValidationError(errors)

    def clean(self, raw_value: Any) -> Any:
        """Orchestrates Stages 1 -> 2 -> 3 in exact Django order."""
        value = self.to_python(raw_value)
        self.validate(value)
        self.run_validators(value)
        return value


class CharField(FormField):
    def __init__(self, *, max_length: int | None = None, strip: bool = True, **kw: Any) -> None:
        super().__init__(**kw)
        self.max_length = max_length
        self.strip = strip
        if max_length is not None:
            self.validators.append(self._check_max_length)

    def _check_max_length(self, value: str) -> None:
        if len(value) > self.max_length:
            raise ValidationError(
                f"Ensure this value has at most {self.max_length} characters."
            )

    def to_python(self, value: Any) -> str:
        if value in EMPTY_VALUES:
            return ""
        text = str(value)
        return text.strip() if self.strip else text


class IntegerField(FormField):
    def __init__(self, *, min_value: int | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        if min_value is not None:
            self.validators.append(self._make_min_validator(min_value))

    @staticmethod
    def _make_min_validator(limit: int) -> Callable[[int], None]:
        def _validate(val: int) -> None:
            if val < limit:
                raise ValidationError(
                    f"Ensure this value is greater than or equal to {limit}."
                )

        return _validate

    def to_python(self, value: Any) -> int | None:
        if value in EMPTY_VALUES:
            return None
        try:
            return int(str(value).strip())
        except (ValueError, TypeError) as exc:
            raise ValidationError("Enter a whole number.") from exc


class DeclarativeFieldsMetaclass(type):
    """Mirrors `django.forms.forms.DeclarativeFieldsMetaclass`."""

    def __new__(
        mcs, name: str, bases: tuple[type, ...], namespace: dict[str, Any]
    ) -> type:
        inherited_fields: dict[str, FormField] = {}
        for base in bases:
            if hasattr(base, "base_fields"):
                inherited_fields.update(copy.deepcopy(base.base_fields))

        declared_fields = {
            k: namespace.pop(k)
            for k in list(namespace.keys())
            if isinstance(namespace[k], FormField)
        }
        inherited_fields.update(declared_fields)
        namespace["base_fields"] = inherited_fields
        return super().__new__(mcs, name, bases, namespace)


class MiniForm(metaclass=DeclarativeFieldsMetaclass):
    """Mirrors `django.forms.BaseForm` + `Form`."""

    base_fields: dict[str, FormField]

    def __init__(
        self,
        data: dict[str, Any] | None = None,
        initial: dict[str, Any] | None = None,
        prefix: str = "",
    ) -> None:
        self.is_bound = data is not None
        self.data = data or {}
        self.initial = initial or {}
        self.prefix = prefix
        # Deep-copy base_fields per instance so mutating self.fields never leaks globally!
        self.fields: dict[str, FormField] = copy.deepcopy(self.base_fields)
        self._errors: dict[str, list[str]] | None = None
        self.cleaned_data: dict[str, Any] = {}

    def add_prefix(self, field_name: str) -> str:
        return f"{self.prefix}-{field_name}" if self.prefix else field_name

    def add_error(self, field: str | None, error: ValidationError | str) -> None:
        key = field or NON_FIELD_ERRORS
        msgs = error.messages if isinstance(error, ValidationError) else [str(error)]
        self._errors.setdefault(key, []).extend(msgs)
        if key in self.cleaned_data:
            del self.cleaned_data[key]

    @property
    def errors(self) -> dict[str, list[str]]:
        if self._errors is None:
            self.full_clean()
        return self._errors

    def is_valid(self) -> bool:
        return self.is_bound and not self.errors

    def full_clean(self) -> None:
        self._errors = {}
        if not self.is_bound:
            # Unbound forms NEVER validate or populate errors!
            return
        self.cleaned_data = {}
        self._clean_fields()
        self._clean_form()

    def _clean_fields(self) -> None:
        for name, field in self.fields.items():
            raw_val = self.data.get(self.add_prefix(name))
            try:
                # Stages 1, 2, 3: field.clean()
                value = field.clean(raw_val)
                self.cleaned_data[name] = value

                # Stage 4: optional form.clean_<fieldname>() hook
                custom_hook = getattr(self, f"clean_{name}", None)
                if custom_hook is not None:
                    self.cleaned_data[name] = custom_hook()
            except ValidationError as exc:
                self.add_error(name, exc)

    def _clean_form(self) -> None:
        try:
            # Stage 5: cross-field form.clean() hook
            cleaned = self.clean()
            if cleaned is not None:
                self.cleaned_data = cleaned
        except ValidationError as exc:
            self.add_error(None, exc)

    def clean(self) -> dict[str, Any]:
        return self.cleaned_data


# --- Example NexusStore Promotional Pricing Form ---
class PromoPricingForm(MiniForm):
    sku = CharField(max_length=16)
    price_cents = IntegerField(min_value=100)
    discount_cents = IntegerField(min_value=0, required=False)

    def clean_sku(self) -> str:
        sku = self.cleaned_data["sku"].upper()
        if not sku.startswith("NX-"):
            raise ValidationError("SKU must start with 'NX-'.")
        return sku

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        price = cleaned.get("price_cents")
        discount = cleaned.get("discount_cents") or 0
        # Notice: check that `price` passed Stage 1–3 before comparing!
        if price is not None and discount >= price:
            raise ValidationError("Discount must be strictly less than base price.")
        cleaned["discount_cents"] = discount
        return cleaned


if __name__ == "__main__":
    # 1. Unbound form (`data=None`) -> is_valid() is False, errors is {}
    unbound = PromoPricingForm()
    assert unbound.is_bound is False
    assert unbound.is_valid() is False
    assert unbound.errors == {}

    # 2. Bound to empty dict (`data={}`) -> is_bound is True, triggers required errors!
    empty_bound = PromoPricingForm({})
    assert empty_bound.is_bound is True
    assert empty_bound.is_valid() is False
    assert "sku" in empty_bound.errors and "price_cents" in empty_bound.errors

    # 3. Cross-field failure (discount >= price)
    bad_promo = PromoPricingForm(
        {"sku": " nx-lap-14 ", "price_cents": "5000", "discount_cents": "5000"}
    )
    assert not bad_promo.is_valid()
    assert NON_FIELD_ERRORS in bad_promo.errors

    # 4. Valid submission through all 5 stages
    ok_promo = PromoPricingForm(
        {"sku": " nx-lap-14 ", "price_cents": "199900", "discount_cents": "20000"}
    )
    assert ok_promo.is_valid()
    assert ok_promo.cleaned_data == {
        "sku": "NX-LAP-14",
        "price_cents": 199900,
        "discount_cents": 20000,
    }
    print("[Ch08 FormEngine] Verified bound/unbound states and 5-stage validation pipeline!")
