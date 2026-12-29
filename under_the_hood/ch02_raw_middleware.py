"""
Chapter 2.4: Nested closure-based Middleware Onion in pure Python.
"""
from collections.abc import Callable


def timing_middleware(get_response: Callable) -> Callable:
    def middleware(request: dict) -> dict:
        print("[Timing] Request entering")
        request["start_time"] = 100.0
        response = get_response(request)
        response["headers"]["X-Elapsed"] = "12ms"
        print("[Timing] Response exiting")
        return response

    return middleware


def maintenance_mode_middleware(get_response: Callable) -> Callable:
    def middleware(request: dict) -> dict:
        print("[Maintenance] Checking store status")
        if request.get("maintenance_active"):
            print("[Maintenance] Short-circuiting request")
            return {"status": 503, "body": "Store under maintenance", "headers": {}}

        response = get_response(request)
        print("[Maintenance] Response exiting")
        return response

    return middleware


def core_view_handler(request: dict) -> dict:
    print("  -> [View] Executing NexusStore checkout view")
    return {"status": 200, "body": "Checkout complete", "headers": {}}


def build_middleware_chain(
    middlewares: list[Callable], view_handler: Callable
) -> Callable:
    handler = view_handler
    for mw in reversed(middlewares):
        handler = mw(handler)
    return handler


if __name__ == "__main__":
    handler = build_middleware_chain(
        [timing_middleware, maintenance_mode_middleware],
        core_view_handler,
    )

    print("--- Normal Request ---")
    res = handler({"path": "/checkout/", "maintenance_active": False})
    assert res["status"] == 200 and res["headers"]["X-Elapsed"] == "12ms"
    print("Final Response:", res)

    print("\n--- Maintenance Request ---")
    res_blocked = handler({"path": "/checkout/", "maintenance_active": True})
    assert res_blocked["status"] == 503 and res_blocked["headers"]["X-Elapsed"] == "12ms"
    print("Final Response:", res_blocked)
