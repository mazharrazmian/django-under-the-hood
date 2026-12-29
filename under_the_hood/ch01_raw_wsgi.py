"""
Chapter 1.2: Bare-bones WSGI application in pure Python (PEP 3333).
Run `python under_the_hood/ch01_raw_wsgi.py` for an automated self-test,
or `python under_the_hood/ch01_raw_wsgi.py --serve` to listen on port 8000.
"""
from collections.abc import Callable, Iterable
import sys
from wsgiref.simple_server import make_server


def raw_nexus_app(environ: dict, start_response: Callable) -> Iterable[bytes]:
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")

    if path == "/health" and method == "GET":
        status = "200 OK"
        body = b'{"store": "NexusStore", "status": "operational"}'
    else:
        status = "404 Not Found"
        body = b'{"error": "Endpoint not found"}'

    headers = [
        ("Content-Type", "application/json"),
        ("Content-Length", str(len(body))),
    ]
    start_response(status, headers)
    return [body]


def _self_test() -> None:
    captured: dict = {}

    def fake_start_response(status: str, headers: list[tuple[str, str]]) -> None:
        captured["status"] = status
        captured["headers"] = dict(headers)

    chunks = list(
        raw_nexus_app(
            {"REQUEST_METHOD": "GET", "PATH_INFO": "/health"},
            fake_start_response,
        )
    )
    assert captured["status"] == "200 OK"
    assert b'"operational"' in chunks[0]
    print("[Ch01 WSGI] Self-test passed:", captured["status"], chunks[0].decode())


if __name__ == "__main__":
    if "--serve" in sys.argv:
        with make_server("127.0.0.1", 8000, raw_nexus_app) as server:
            print("Serving raw WSGI on http://127.0.0.1:8000...")
            server.serve_forever()
    else:
        _self_test()
