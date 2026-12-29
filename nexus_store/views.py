"""Core HTTP views from Chapter 1 (HttpResponse & StreamingHttpResponse)."""
import csv

from django.http import HttpRequest, HttpResponse, StreamingHttpResponse


def storefront_health(request: HttpRequest) -> HttpResponse:
    """Minimal synchronous health endpoint (Chapter 1.1)."""
    return HttpResponse(
        "NexusStore API Online",
        content_type="text/plain",
        status=200,
    )


class EchoBuffer:
    """Implements only the write() method required by csv.writer (Chapter 1.4)."""

    def write(self, value: str) -> str:
        return value


def export_orders_csv(request: HttpRequest) -> StreamingHttpResponse:
    """Streams CSV rows incrementally without buffering the entire file in RAM."""
    rows = (
        ["order_id", "total"],
        ["1001", "49.99"],
        ["1002", "120.00"],
    )
    writer = csv.writer(EchoBuffer())
    response = StreamingHttpResponse(
        (writer.writerow(row).encode("utf-8") for row in rows),
        content_type="text/csv",
    )
    response["Content-Disposition"] = 'attachment; filename="orders.csv"'
    return response
