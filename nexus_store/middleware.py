"""Dual sync/async StoreRegionMiddleware from Chapter 2.5."""
from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.http import HttpRequest, HttpResponse


class StoreRegionMiddleware:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        # Inspect the next layer once at startup, not on every request
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    def __call__(self, request: HttpRequest):
        if iscoroutinefunction(self):
            return self.__acall__(request)

        request.store_region = request.headers.get("X-Store-Region", "US")
        response: HttpResponse = self.get_response(request)
        response["X-Served-Region"] = request.store_region
        return response

    async def __acall__(self, request: HttpRequest):
        request.store_region = request.headers.get("X-Store-Region", "US")
        response: HttpResponse = await self.get_response(request)
        response["X-Served-Region"] = request.store_region
        return response
