"""
Chapter 10.3 & 10.4: Custom Authentication and Object-Level Authorization Backends.

1. `EmailOrUsernameBackend`: Authenticates customers by either email or username while
   running dummy password hasher work on missing accounts to prevent user-enumeration
   timing attacks.
2. `OrderOwnershipBackend`: Implements object-level permissions (`user.has_perm(perm, obj=order)`)
   so customers can only view or cancel their own orders (preventing IDOR vulnerabilities).
"""
from checkout.models import Order
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import BaseBackend, ModelBackend
from django.db.models import Q

UserModel = get_user_model()


class EmailOrUsernameBackend(ModelBackend):
    """Allows sign-in with either `username` or `email`."""

    def authenticate(self, request, username: str | None = None, password: str | None = None, **kwargs):
        identifier = username or kwargs.get("email")
        if not identifier or password is None:
            return None

        user = (
            UserModel._default_manager.filter(
                Q(username__iexact=identifier) | Q(email__iexact=identifier)
            )
            .order_by("id")
            .first()
        )
        if user is None:
            # Run the default password hasher once to equalize response latency
            # against valid accounts (mitigating timing-based email enumeration!).
            UserModel().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None


class OrderOwnershipBackend(BaseBackend):
    """
    Handles object-level authorization queries when `obj` is an `Order` instance:
        request.user.has_perm("checkout.view_order", order)
        request.user.has_perm("checkout.cancel_order", order)
    """

    SUPPORTED_ORDER_PERMS = {
        "checkout.view_order",
        "checkout.change_order",
        "checkout.cancel_order",
    }

    def has_perm(self, user_obj, perm: str, obj=None) -> bool:
        if not user_obj.is_active or not user_obj.is_authenticated:
            return False
        if obj is None or not isinstance(obj, Order):
            return False
        if perm not in self.SUPPORTED_ORDER_PERMS:
            return False
        return bool(user_obj.is_staff or obj.user_id == user_obj.id)
