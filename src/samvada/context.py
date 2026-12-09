"""What the core hands to a plugin. Plugins never touch core internals directly."""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .events import EventBus


class Backend(Protocol):
    """The part of the engine plugins may use. The real Engine and test fakes both fit."""
    address: str
    def send(self, destination_hash: str, content: str, title: str = "", method: str = "direct") -> dict: ...
    def has_path(self, destination_hash: str) -> bool: ...
    def request_path(self, destination_hash: str) -> None: ...
    def hops_to(self, destination_hash: str) -> int | None: ...


class KV:
    """Small per-plugin key/value storage (JSON values)."""
    def __init__(self, store: Any, plugin: str) -> None:
        self._s, self._p = store, plugin

    def get(self, key: str, default: Any = None) -> Any: return self._s.kv_get(self._p, key, default)
    def set(self, key: str, value: Any) -> None: self._s.kv_set(self._p, key, value)
    def delete(self, key: str) -> None: self._s.kv_delete(self._p, key)
    def keys(self, prefix: str = "") -> list[str]: return self._s.kv_keys(self._p, prefix)


class LxmfFacade:
    def __init__(self, store: Any, backend: Backend) -> None:
        self._s, self._b = store, backend

    @property
    def address(self) -> str: return self._b.address
    def send(self, destination_hash: str, content: str, title: str = "", method: str = "direct") -> dict:
        return self._b.send(destination_hash, content, title, method)
    def conversations(self) -> list[dict]: return self._s.conversations()
    def messages(self, peer: str, limit: int = 50) -> list[dict]: return self._s.messages(peer, limit)
    def announces(self, aspect: str | None = None, q: str | None = None, limit: int = 200) -> list[dict]:
        return self._s.announces(aspect, q, limit)


class RnsFacade:
    def __init__(self, backend: Backend) -> None:
        self._b = backend

    def has_path(self, destination_hash: str) -> bool: return self._b.has_path(destination_hash)
    def request_path(self, destination_hash: str) -> None: self._b.request_path(destination_hash)
    def hops_to(self, destination_hash: str) -> int | None: return self._b.hops_to(destination_hash)


@dataclass
class Context:
    plugin_name: str
    bus: EventBus
    kv: KV | None = None
    lxmf: LxmfFacade | None = None
    rns: RnsFacade | None = None
    storage_path: Path | None = None
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("samvada.plugin"))
    config: dict[str, Any] = field(default_factory=dict)
