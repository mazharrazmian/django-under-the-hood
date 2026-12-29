"""
Chapter 11.2: Deconstructing Python's Event Loop Boundary (`SynchronousOnlyOperation`),
Thread-Sensitive `sync_to_async` / `async_to_sync` Adapters, and Django 6.1's
`django.tasks` Enqueue/Worker Architecture in Pure Python.
"""
import asyncio
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
import contextvars
from dataclasses import dataclass
from enum import StrEnum
from functools import wraps
import json
import threading
from typing import Any
import uuid


class SynchronousOnlyOperation(Exception):
    """Mirrors `django.core.exceptions.SynchronousOnlyOperation`."""


def async_unsafe(message: str) -> Callable:
    """
    Mirrors `django.utils.asyncio.async_unsafe`.
    Blocks synchronous blocking I/O (like psycopg/sqlite3 socket/disk calls)
    from freezing a running `asyncio` event loop thread!
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            if loop is not None and loop.is_running():
                raise SynchronousOnlyOperation(message)
            return func(*args, **kwargs)

        return wrapper

    return decorator


# Dedicated single-thread executor preserving thread-local DB connection affinity
_THREAD_SENSITIVE_EXECUTOR = ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="django_thread_sensitive"
)
_UNBOUNDED_POOL = ThreadPoolExecutor(
    max_workers=4, thread_name_prefix="django_threadpool"
)


def mini_sync_to_async(
    func: Callable, *, thread_sensitive: bool = True
) -> Callable[..., Coroutine[Any, Any, Any]]:
    """
    Mirrors `asgiref.sync.sync_to_async`.
    - `thread_sensitive=True` (Django's default): Dispatches onto a pinned thread
      so `threading.local()` database connections and transactions stay coherent.
    - `thread_sensitive=False`: Runs across a multi-worker pool for independent I/O.
    - Propagates `contextvars` across the thread boundary!
    """
    executor = _THREAD_SENSITIVE_EXECUTOR if thread_sensitive else _UNBOUNDED_POOL

    @wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        loop = asyncio.get_running_loop()
        ctx = contextvars.copy_context()
        return await loop.run_in_executor(
            executor, lambda: ctx.run(func, *args, **kwargs)
        )

    return wrapper


def mini_async_to_sync(coro_func: Callable[..., Coroutine[Any, Any, Any]]) -> Callable:
    """Mirrors `asgiref.sync.async_to_sync`."""

    @wraps(coro_func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop is None:
            return asyncio.run(coro_func(*args, **kwargs))

        # If a loop is already running on this thread, run in an isolated worker thread
        result_box: dict[str, Any] = {}

        def _runner() -> None:
            try:
                result_box["value"] = asyncio.run(coro_func(*args, **kwargs))
            except BaseException as exc:  # noqa: BLE001
                result_box["error"] = exc

        t = threading.Thread(target=_runner)
        t.start()
        t.join()
        if "error" in result_box:
            raise result_box["error"]
        return result_box["value"]

    return wrapper


# --- Part 2: Rebuilding Django 6.1's `django.tasks` Framework ---
class MiniTaskStatus(StrEnum):
    READY = "READY"
    RUNNING = "RUNNING"
    SUCCESSFUL = "SUCCESSFUL"
    FAILED = "FAILED"


@dataclass
class MiniTaskResult:
    id: str
    task_name: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    status: MiniTaskStatus = MiniTaskStatus.READY
    return_value: Any = None
    error: str | None = None


class MiniTaskBroker:
    """In-memory queue demonstrating JSON-serialization boundaries & worker draining."""

    def __init__(self) -> None:
        self.queue: list[tuple[Callable, MiniTaskResult]] = []
        self.results: dict[str, MiniTaskResult] = {}

    def enqueue(self, func: Callable, *args: Any, **kwargs: Any) -> MiniTaskResult:
        # Enforce Django 6.1's strict JSON-serializable argument rule!
        json.dumps({"args": args, "kwargs": kwargs})
        res = MiniTaskResult(
            id=str(uuid.uuid4()),
            task_name=func.__name__,
            args=args,
            kwargs=kwargs,
        )
        self.results[res.id] = res
        self.queue.append((func, res))
        return res

    def drain_worker(self) -> int:
        processed = 0
        while self.queue:
            func, res = self.queue.pop(0)
            res.status = MiniTaskStatus.RUNNING
            try:
                res.return_value = func(*res.args, **res.kwargs)
                res.status = MiniTaskStatus.SUCCESSFUL
            except Exception as exc:  # noqa: BLE001
                res.error = repr(exc)
                res.status = MiniTaskStatus.FAILED
            processed += 1
        return processed


class MiniTask:
    def __init__(self, func: Callable, broker: MiniTaskBroker, queue_name: str = "default") -> None:
        self.func = func
        self.broker = broker
        self.queue_name = queue_name

    def enqueue(self, *args: Any, **kwargs: Any) -> MiniTaskResult:
        return self.broker.enqueue(self.func, *args, **kwargs)

    async def aenqueue(self, *args: Any, **kwargs: Any) -> MiniTaskResult:
        return await mini_sync_to_async(self.enqueue, thread_sensitive=False)(
            *args, **kwargs
        )


# Simulated thread-local ORM connection to test thread_sensitive=True
_THREAD_LOCAL_DB = threading.local()


@async_unsafe("Cannot run blocking SQL inside an active asyncio event loop!")
def _blocking_orm_query() -> int:
    if not hasattr(_THREAD_LOCAL_DB, "conn_id"):
        _THREAD_LOCAL_DB.conn_id = threading.get_ident()
    return _THREAD_LOCAL_DB.conn_id


async def _self_test() -> None:
    # 1. Direct call inside async coroutine MUST raise SynchronousOnlyOperation
    try:
        _blocking_orm_query()
        raise AssertionError("Expected SynchronousOnlyOperation!")
    except SynchronousOnlyOperation:
        pass

    # 2. Wrapping with thread_sensitive=True runs safely on the SAME pinned thread!
    safe_query = mini_sync_to_async(_blocking_orm_query, thread_sensitive=True)
    t1, t2 = await asyncio.gather(safe_query(), safe_query())
    assert t1 == t2 and t1 != threading.get_ident()

    # 3. Verify MiniTask JSON-serialization check & worker execution
    broker = MiniTaskBroker()
    send_receipt = MiniTask(
        lambda order_id: {"sent_order_id": order_id}, broker=broker
    )
    queued = await send_receipt.aenqueue(1042)
    assert queued.status == MiniTaskStatus.READY
    broker.drain_worker()
    assert queued.status == MiniTaskStatus.SUCCESSFUL
    assert queued.return_value == {"sent_order_id": 1042}
    print("[Ch11 Async & Tasks] Verified SynchronousOnlyOperation, thread_sensitive sync_to_async, and Task Worker!")


if __name__ == "__main__":
    mini_async_to_sync(_self_test)()
