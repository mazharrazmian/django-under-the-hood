"""
Chapter 4: Deconstructing Class-Based Views (CBVs) into Function-Based Views.
Rebuilds Django's base `View` (`as_view()`, `setup()`, `dispatch()`), Mixin MRO,
and a generic `MiniListView` using nothing but plain Python classes and closures.
"""
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class MiniRequest:
    method: str
    path: str = "/"
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class MiniResponse:
    body: dict | str
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)


class BaseView:
    """Rebuilds django.views.generic.base.View from scratch."""

    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def __init__(self, **kwargs):
        # Store keyword arguments passed into MyView.as_view(paginate_by=10)
        for key, value in kwargs.items():
            setattr(self, key, value)

    @classmethod
    def as_view(cls, **initkwargs) -> Callable:
        """
        Factory returning a standard Function-Based View closure!
        Every request instantiates a fresh `cls(**initkwargs)` so per-request
        attributes on `self` never leak across concurrent threads/coroutines.
        """
        for key in initkwargs:
            if key in cls.http_method_names:
                raise TypeError(f"Cannot shadow HTTP method name '{key}' in as_view().")
            if not hasattr(cls, key):
                raise TypeError(
                    f"{cls.__name__}() received an invalid keyword '{key}'."
                )

        def view(request: MiniRequest, *args, **kwargs) -> MiniResponse:
            self = cls(**initkwargs)
            self.setup(request, *args, **kwargs)
            return self.dispatch(request, *args, **kwargs)

        view.view_class = cls
        view.view_initkwargs = initkwargs
        view.__name__ = cls.__name__
        return view

    def setup(self, request: MiniRequest, *args, **kwargs) -> None:
        self.request = request
        self.args = args
        self.kwargs = kwargs

    def dispatch(self, request: MiniRequest, *args, **kwargs) -> MiniResponse:
        method_name = request.method.lower()
        if method_name in self.http_method_names:
            handler = getattr(self, method_name, self.http_method_not_allowed)
        else:
            handler = self.http_method_not_allowed
        return handler(request, *args, **kwargs)

    def http_method_not_allowed(
        self, request: MiniRequest, *args, **kwargs
    ) -> MiniResponse:
        allowed = [m.upper() for m in self.http_method_names if hasattr(self, m)]
        return MiniResponse(
            body={"error": "Method Not Allowed"},
            status=405,
            headers={"Allow": ", ".join(allowed)},
        )


class RegionContextMixin:
    """Cooperative mixin extending get_context_data() via Python's MRO."""

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context["region"] = self.request.headers.get("X-Store-Region", "US")
        return context


class MiniListView(BaseView):
    """Rebuilds django.views.generic.ListView hooks."""

    items: list = []

    def get_queryset(self) -> list:
        return list(self.items)

    def get_context_data(self, **kwargs) -> dict:
        context = {"object_list": self.get_queryset()}
        context.update(kwargs)
        return context

    def get(self, request: MiniRequest, *args, **kwargs) -> MiniResponse:
        context = self.get_context_data()
        return MiniResponse(body=context, status=200)


class CatalogProductListView(RegionContextMixin, MiniListView):
    items = [
        {"sku": "LAP-01", "title": "Pro Laptop 14"},
        {"sku": "KBD-02", "title": "Mechanical Keyboard"},
    ]


if __name__ == "__main__":
    # 1. Inspect MRO: RegionContextMixin -> MiniListView -> BaseView -> object
    mro_names = [c.__name__ for c in CatalogProductListView.__mro__]
    assert mro_names == [
        "CatalogProductListView",
        "RegionContextMixin",
        "MiniListView",
        "BaseView",
        "object",
    ]

    # 2. Generate an FBV callable from the CBV class
    fbv_callable = CatalogProductListView.as_view()
    res_get = fbv_callable(
        MiniRequest(method="GET", headers={"X-Store-Region": "EU"})
    )
    assert res_get.status == 200
    assert res_get.body["region"] == "EU"
    assert len(res_get.body["object_list"]) == 2

    # 3. Verify automatic 405 Method Not Allowed on unimplemented POST
    res_post = fbv_callable(MiniRequest(method="POST"))
    assert res_post.status == 405 and res_post.headers["Allow"] == "GET"
    print("[Ch04 CBVs] Rebuilt View.as_view(), MRO Mixins, and MiniListView successfully!")
