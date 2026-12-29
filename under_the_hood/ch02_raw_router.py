"""
Chapter 2.2: Custom regex/converter URL dispatcher (SimpleRoute & SimpleRouter).
"""
from collections.abc import Callable
import re


class RouteNotFound(Exception):
    pass


class SimpleRoute:
    """Mimics django.urls.resolvers.URLPattern."""

    CONVERTERS: dict[str, tuple[str, Callable]] = {
        "int": (r"[0-9]+", int),
        "slug": (r"[-a-zA-Z0-9_]+", str),
        "str": (r"[^/]+", str),
    }

    def __init__(self, route: str, view: Callable, name: str | None = None):
        self.route = route
        self.view = view
        self.name = name
        self.casters: dict[str, Callable] = {}
        self.regex = self._compile_route(route)

    def _compile_route(self, route: str) -> re.Pattern:
        pattern = "^"
        last_pos = 0

        for match in re.finditer(r"<(\w+):(\w+)>", route):
            converter_name, param_name = match.groups()
            regex_fragment, caster_fn = self.CONVERTERS[converter_name]
            pattern += re.escape(route[last_pos : match.start()])
            pattern += f"(?P<{param_name}>{regex_fragment})"
            self.casters[param_name] = caster_fn
            last_pos = match.end()

        pattern += re.escape(route[last_pos:]) + "$"
        return re.compile(pattern)

    def resolve(self, path: str) -> tuple[Callable, dict] | None:
        match = self.regex.match(path)
        if not match:
            return None
        kwargs = {
            key: self.casters[key](val) for key, val in match.groupdict().items()
        }
        return self.view, kwargs


class SimpleRouter:
    """Mimics django.urls.resolvers.URLResolver."""

    def __init__(self, routes: list[SimpleRoute]):
        self.routes = routes

    def resolve(self, path: str) -> tuple[Callable, dict]:
        for route in self.routes:
            result = route.resolve(path)
            if result is not None:
                return result
        raise RouteNotFound(f"No route matched: {path}")


def product_detail_view(request, category: str, product_id: int) -> str:
    return f"Category={category}, ID={product_id} (type={type(product_id).__name__})"


if __name__ == "__main__":
    router = SimpleRouter(
        [
            SimpleRoute(
                "products/<slug:category>/<int:product_id>/",
                product_detail_view,
            ),
        ]
    )
    view_fn, extracted_kwargs = router.resolve("products/laptops/9081/")
    output = view_fn(None, **extracted_kwargs)
    assert output == "Category=laptops, ID=9081 (type=int)"
    print("[Ch02 Router]", output)
