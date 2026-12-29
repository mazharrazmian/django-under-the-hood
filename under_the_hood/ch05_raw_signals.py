"""
Chapter 5.5: Rebuilding Django's Signal Dispatcher (`django.dispatch.Signal`).

Exposes why Django signals are synchronous in-process observer callbacks—NOT
asynchronous background tasks—and demonstrates weakref garbage-collection behavior,
`sender` filtering, `dispatch_uid` deduplication, and `send_robust()`.
"""
from collections.abc import Callable
import inspect
from typing import Any
import weakref


def _make_weak_ref(receiver: Callable) -> Callable[[], Callable | None]:
    """Uses WeakMethod for bound instance methods and weakref.ref for functions."""
    if inspect.ismethod(receiver):
        return weakref.WeakMethod(receiver)
    return weakref.ref(receiver)


class MiniSignal:
    """Deconstructed version of `django.dispatch.Signal`."""

    def __init__(self) -> None:
        # List of ((lookup_id, sender_id), receiver_or_weakref, is_weak)
        self._receivers: list[tuple[tuple[Any, int], Any, bool]] = []

    def connect(
        self,
        receiver: Callable,
        sender: Any = None,
        weak: bool = True,
        dispatch_uid: str | None = None,
    ) -> None:
        lookup_id = dispatch_uid if dispatch_uid is not None else id(receiver)
        sender_id = 0 if sender is None else id(sender)
        lookup_key = (lookup_id, sender_id)

        # Deduplicate if this (lookup_id, sender_id) is already connected
        for existing_key, _, _ in self._receivers:
            if existing_key == lookup_key:
                return

        stored_ref = _make_weak_ref(receiver) if weak else receiver
        self._receivers.append((lookup_key, stored_ref, weak))

    def _live_receivers(self, sender: Any) -> list[Callable]:
        sender_id = id(sender)
        alive_entries: list[tuple[tuple[Any, int], Any, bool]] = []
        matched_callables: list[Callable] = []

        for key, stored_ref, is_weak in self._receivers:
            _, registered_sender_id = key
            fn = stored_ref() if is_weak else stored_ref
            if fn is None:
                # Receiver was garbage-collected; prune dead weakref automatically!
                continue
            alive_entries.append((key, stored_ref, is_weak))
            if registered_sender_id in (0, sender_id):
                matched_callables.append(fn)

        self._receivers = alive_entries
        return matched_callables

    def send(self, sender: Any, **named: Any) -> list[tuple[Callable, Any]]:
        """
        Synchronously invokes every connected receiver on the current call stack.
        If any receiver raises an exception, execution halts immediately (potentially
        rolling back the caller's database transaction!).
        """
        return [
            (receiver, receiver(sender=sender, **named))
            for receiver in self._live_receivers(sender)
        ]

    def send_robust(
        self, sender: Any, **named: Any
    ) -> list[tuple[Callable, Any | Exception]]:
        """Catches exceptions from receivers and returns them in the response tuple list."""
        responses: list[tuple[Callable, Any | Exception]] = []
        for receiver in self._live_receivers(sender):
            try:
                responses.append((receiver, receiver(sender=sender, **named)))
            except Exception as exc:  # noqa: BLE001
                responses.append((receiver, exc))
        return responses


if __name__ == "__main__":
    import gc

    post_save_signal = MiniSignal()
    events: list[str] = []

    class DummyOrder:
        pass

    def audit_receiver(sender: Any, instance: dict, created: bool, **kwargs: Any) -> str:
        msg = f"Audited {instance['sku']} (created={created})"
        events.append(msg)
        return msg

    # 1. Test dispatch_uid deduplication (connecting twice only registers once)
    post_save_signal.connect(
        audit_receiver, sender=DummyOrder, dispatch_uid="order_audit"
    )
    post_save_signal.connect(
        audit_receiver, sender=DummyOrder, dispatch_uid="order_audit"
    )

    # 2. Demonstrate weak=True trap: ephemeral lambda with no external variable reference
    post_save_signal.connect(
        lambda sender, **kw: events.append("GHOST_LAMBDA"),
        sender=DummyOrder,
        weak=True,
    )
    gc.collect()  # Ephemeral lambda is garbage-collected immediately!

    results = post_save_signal.send(
        sender=DummyOrder,
        instance={"sku": "NX-2026-00501"},
        created=True,
    )
    assert len(results) == 1
    assert events == ["Audited NX-2026-00501 (created=True)"]
    print("[Ch05 Signals] Synchronous dispatch, dispatch_uid deduplication, and weakref GC verified!")
