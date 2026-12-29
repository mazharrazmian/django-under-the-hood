"""
Chapter 3.2–3.5: Pure-Python sync & async view decorators using functools.wraps
and inspect.iscoroutinefunction.
"""
import asyncio
from collections.abc import Callable
from functools import wraps
import inspect
import uuid


def require_idempotency_key_pure(view_func: Callable) -> Callable:
    if inspect.iscoroutinefunction(view_func):
        @wraps(view_func)
        async def async_wrapper(request: dict, *args, **kwargs) -> dict:
            raw_key = request.get("headers", {}).get("Idempotency-Key")
            if not raw_key:
                return {"status": 400, "error": "Missing Idempotency-Key"}
            request["idempotency_key"] = uuid.UUID(raw_key)
            return await view_func(request, *args, **kwargs)

        return async_wrapper

    @wraps(view_func)
    def sync_wrapper(request: dict, *args, **kwargs) -> dict:
        raw_key = request.get("headers", {}).get("Idempotency-Key")
        if not raw_key:
            return {"status": 400, "error": "Missing Idempotency-Key"}
        request["idempotency_key"] = uuid.UUID(raw_key)
        return view_func(request, *args, **kwargs)

    return sync_wrapper


@require_idempotency_key_pure
def sync_submit_order(request: dict) -> dict:
    return {"status": 200, "key": str(request["idempotency_key"])}


@require_idempotency_key_pure
async def async_submit_order(request: dict) -> dict:
    await asyncio.sleep(0.001)
    return {"status": 200, "key": str(request["idempotency_key"]), "async": True}


if __name__ == "__main__":
    sample_uuid = str(uuid.uuid4())
    assert sync_submit_order.__name__ == "sync_submit_order"
    assert sync_submit_order({"headers": {}})["status"] == 400
    ok_sync = sync_submit_order({"headers": {"Idempotency-Key": sample_uuid}})
    assert ok_sync["key"] == sample_uuid

    ok_async = asyncio.run(
        async_submit_order({"headers": {"Idempotency-Key": sample_uuid}})
    )
    assert ok_async["async"] is True and ok_async["key"] == sample_uuid
    print("[Ch03 Decorators] Sync & Async decorator tests passed!")
