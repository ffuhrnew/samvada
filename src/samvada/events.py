"""Tiny async event bus. Core and plugins publish and subscribe by event name."""
from __future__ import annotations
import inspect
import logging
from collections import defaultdict
from typing import Any, Callable

log = logging.getLogger("samvada.events")


class EventBus:
    """Publish/subscribe inside the core process. Handlers may be plain functions or coroutines and run in
    order. The WebSocket endpoint uses subscribe_all to forward every event to connected front ends."""
    def __init__(self) -> None:
        self._subs: dict[str, list[Callable[..., Any]]] = defaultdict(list)
        self._all: list[Callable[[str, dict], Any]] = []

    def subscribe(self, name: str, fn: Callable[..., Any]) -> Callable[[], None]:
        """Subscribe to one event. Returns a function that removes the subscription."""
        self._subs[name].append(fn)
        return lambda: self.unsubscribe(name, fn)

    def unsubscribe(self, name: str, fn: Callable[..., Any]) -> None:
        if fn in self._subs.get(name, []):
            self._subs[name].remove(fn)

    def subscribe_all(self, fn: Callable[[str, dict], Any]) -> Callable[[], None]:
        """Subscribe to every event; fn(name, payload). Used by the WebSocket bridge."""
        self._all.append(fn)
        return lambda: self._all.remove(fn) if fn in self._all else None

    async def emit(self, name: str, payload: dict | None = None) -> None:
        """Deliver to name-specific subscribers first, then to the catch-all ones. Iterates over copies so a
        handler may (un)subscribe while running."""
        payload = payload or {}
        for fn in list(self._subs.get(name, [])):
            await self._call(name, fn, payload)
        for fn in list(self._all):
            await self._call(name, fn, name, payload)

    @staticmethod
    async def _call(name: str, fn: Callable[..., Any], *args: Any) -> None:
        try:
            res = fn(*args)
            if inspect.isawaitable(res):
                await res
        except Exception:  # a broken plugin must never break the core
            log.exception("handler for %r failed", name)
