from checkout import async_views, views
from django.urls import path

app_name = "checkout"

urlpatterns = [
    path("sessions/", views.create_checkout_session, name="create-session"),
    path("submit/", views.submit_order, name="submit-order"),
    path("async-quick-order/", async_views.async_quick_order_view, name="async-quick-order"),
    path("orders/<int:order_id>/", views.order_detail_secure_view, name="order-detail-secure"),
    path("orders/<int:order_id>/capture/", views.capture_payment_view, name="capture-payment"),
    path("shipping-quotes/", views.live_shipping_quotes, name="shipping-quotes"),
    path("carts/<str:session_token>/items/", views.bulk_update_cart_view, name="bulk-update-cart"),
]
