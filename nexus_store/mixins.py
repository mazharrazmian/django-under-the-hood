"""
Chapter 4.4: Reusable Class-Based View Mixins demonstrating Python's C3
Method Resolution Order (`__mro__`) in NexusStore.
"""
from django.core.exceptions import PermissionDenied


class VendorRequiredMixin:
    """Ensures `request.user` is an authenticated vendor before `dispatch()` runs."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated or not getattr(
            request.user, "is_vendor", False
        ):
            raise PermissionDenied("Active vendor account required.")
        return super().dispatch(request, *args, **kwargs)


class AuditLogMixin:
    """Records every mutating request handled by the view."""

    audit_action = "unknown_action"

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            response["X-Audit-Action"] = self.audit_action
        return response
