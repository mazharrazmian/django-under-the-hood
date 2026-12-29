from checkout.models import Order, OrderAuditLog
from django.contrib import admin


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("sku", "user", "status", "total_cents", "created_at")
    list_filter = ("status",)
    search_fields = ("sku",)


@admin.register(OrderAuditLog)
class OrderAuditLogAdmin(admin.ModelAdmin):
    list_display = ("order_sku", "event", "detail", "created_at")
    search_fields = ("order_sku", "event")
