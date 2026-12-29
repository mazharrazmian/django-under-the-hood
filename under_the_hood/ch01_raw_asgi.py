"""
Chapter 1.2: Bare-bones ASGI application in pure Python.
"""
import asyncio
from collections.abc import Callable


async def raw_async_nexus_app(scope: dict, receive: Callable, send: Callable) -> None:
    if scope["type"] != "http":
        return

    event = await receive()
    if event["type"] == "http.request":
        body = b'{"store": "NexusStore", "engine": "ASGI"}'
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": body,
            }
        )


async def _self_test() -> None:
    sent_events: list[dict] = []

    async def fake_receive() -> dict:
        return {"type": "http.request", "body": b""}

    async def fake_send(message: dict) -> None:
        sent_events.append(message)

    await raw_async_nexus_app({"type": "http", "path": "/health"}, fake_receive, fake_send)
    assert sent_events[0]["status"] == 200
    assert b'"ASGI"' in sent_events[1]["body"]
    print("[Ch01 ASGI] Self-test passed:", sent_events[1]["body"].decode())


if __name__ == "__main__":
    asyncio.run(_self_test())
