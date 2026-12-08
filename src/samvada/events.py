"""Tiny async event bus. Core and plugins publish and subscribe by event name."""
from __future__ import annotations
import asyncio
import inspect
from collections import defaultdict
from typing import Any, Callable


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Callable[..., Any]]] = defaultdict(list)

    def subscribe(self, name: str, fn: Callable[..., Any]) -> None:
        self._subs[name].append(fn)

    async def emit(self, name: str, payload: dict | None = None) -> None:
        for fn in list(self._subs.get(name, [])):
            try:
                res = fn(payload or {})
                if inspect.isawaitable(res):
                    await res
            except Exception as exc:  # a broken plugin must not break the core
                print(f"[events] handler for {name!r} failed: {exc!r}")
