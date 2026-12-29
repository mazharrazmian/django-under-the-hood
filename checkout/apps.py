from django.apps import AppConfig


class CheckoutConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "checkout"

    def ready(self) -> None:
        # Register signal receivers when django.setup() populates the app registry
        from checkout import signals  # noqa: F401
