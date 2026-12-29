"""Custom sync & async view decorators from Chapter 3."""
from collections.abc import Callable
from functools import wraps
from urllib.parse import quote
import uuid

from asgiref.sync import iscoroutinefunction
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse


def require_methods(allowed_methods: list[str]) -> Callable:
    """
    Parameterized decorator factory enforcing allowed HTTP methods (Chapter 3.2 & 3.5).
    Supports both synchronous `def` and asynchronous `async def` views.
    """
    normalized_methods = [m.upper() for m in allowed_methods]

    def _build_405() -> JsonResponse:
        response = JsonResponse(
            {
                "error": "Method not allowed",
                "allowed": normalized_methods,
            },
            status=405,
        )
        response["Allow"] = ", ".join(normalized_methods)
        return response

    def decorator(view_func: Callable) -> Callable:
        if iscoroutinefunction(view_func):
            @wraps(view_func)
            async def async_wrapper(
                request: HttpRequest, *args, **kwargs
            ) -> HttpResponse:
                if request.method not in normalized_methods:
                    return _build_405()
                return await view_func(request, *args, **kwargs)

            return async_wrapper

        @wraps(view_func)
        def sync_wrapper(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            if request.method not in normalized_methods:
                return _build_405()
            return view_func(request, *args, **kwargs)

        return sync_wrapper

    return decorator


def _extract_idempotency_uuid(request: HttpRequest) -> tuple[uuid.UUID | None, JsonResponse | None]:
    raw_key = request.headers.get("Idempotency-Key")
    if not raw_key:
        return None, JsonResponse(
            {"error": "Missing required Idempotency-Key header."},
            status=400,
        )
    try:
        return uuid.UUID(raw_key), None
    except ValueError:
        return None, JsonResponse(
            {"error": "Idempotency-Key must be a valid UUID."},
            status=400,
        )


def require_idempotency_key(view_func: Callable) -> Callable:
    """
    Ensures POST/PATCH mutation endpoints receive a valid UUID Idempotency-Key.
    Attaches the parsed UUID to `request.idempotency_key` (Chapter 3.2 & 3.5).
    """
    if iscoroutinefunction(view_func):
        @wraps(view_func)
        async def async_wrapper(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            parsed_uuid, error_response = _extract_idempotency_uuid(request)
            if error_response is not None:
                return error_response
            request.idempotency_key = parsed_uuid
            return await view_func(request, *args, **kwargs)

        return async_wrapper

    @wraps(view_func)
    def sync_wrapper(request: HttpRequest, *args, **kwargs) -> HttpResponse:
        parsed_uuid, error_response = _extract_idempotency_uuid(request)
        if error_response is not None:
            return error_response
        request.idempotency_key = parsed_uuid
        return view_func(request, *args, **kwargs)

    return sync_wrapper


def custom_user_passes_test(
    test_func: Callable, login_url: str = "/accounts/login/"
) -> Callable:
    """Deconstructed version of django.contrib.auth.decorators.user_passes_test (Chapter 3.3)."""
    def decorator(view_func: Callable) -> Callable:
        @wraps(view_func)
        def _wrapper_view(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            if test_func(request.user):
                return view_func(request, *args, **kwargs)
            path = quote(request.get_full_path())
            return HttpResponseRedirect(f"{login_url}?next={path}")

        return _wrapper_view

    return decorator


vendor_required = custom_user_passes_test(
    lambda user: user.is_authenticated and getattr(user, "is_vendor", False),
    login_url="/vendors/login/",
)
