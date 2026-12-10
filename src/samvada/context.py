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
    def announce(self) -> None: ...


class KV:
    """Small per-plugin key/value storage (JSON values)."""
    def __init__(self, store: Any, plugin: str) -> None:
        self._s, self._p = store, plugin

    def get(self, key: str, default: Any = None) -> Any: return self._s.kv_get(self._p, key, default)
    def set(self, key: str, value: Any) -> None: self._s.kv_set(self._p, key, value)
    def delete(self, key: str) -> None: self._s.kv_delete(self._p, key)
    def keys(self, prefix: str = "") -> list[str]: return self._s.kv_keys(self._p, prefix)


class LxmfFacade:
    """Messaging for plugins: send, and read conversations/announces. Reads go straight to the store."""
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
    """Reticulum access for plugins: simple helpers, plus the full Reticulum API as an escape hatch."""

    def __init__(self, backend: Backend, storage_path: Path | None = None) -> None:
        self._b = backend
        self._storage = storage_path
        self._identity: Any = None

    @property
    def lib(self) -> Any:
        """The `RNS` module itself. Use it for everything the helpers do not cover: your own destinations, links,
        resources, request handlers. Plugins run inside the core process, so this is the real Reticulum instance.
        Clean up what you create when the plugin is disabled (register a function with `@plugin.on_stop`)."""
        import RNS
        return RNS

    def identity(self) -> Any:
        """This plugin's OWN Reticulum identity (an `RNS.Identity`), created on first use and kept in the plugin's
        storage folder. It is separate from the core's identity, so a plugin can have its own address."""
        if self._identity is None:
            if self._storage is None:
                raise RuntimeError("this plugin has no storage folder")
            RNS = self.lib
            path = self._storage / "identity"
            if path.exists():
                self._identity = RNS.Identity.from_file(str(path))
            else:
                self._storage.mkdir(parents=True, exist_ok=True)
                self._identity = RNS.Identity()
                self._identity.to_file(str(path))
                path.chmod(0o600)               # it is a private key
        return self._identity

    def announce(self) -> None:
        """Ask the core to announce now (the same as POST /api/v1/announce)."""
        self._b.announce()

    def has_path(self, destination_hash: str) -> bool: return self._b.has_path(destination_hash)
    def request_path(self, destination_hash: str) -> None: self._b.request_path(destination_hash)
    def hops_to(self, destination_hash: str) -> int | None: return self._b.hops_to(destination_hash)


@dataclass
class Context:
    """The single object every plugin function receives first. Everything a plugin may use hangs off it:
    event bus, kv storage, lxmf, rns, a private storage folder, a logger and its config."""
    plugin_name: str
    bus: EventBus
    kv: KV | None = None
    lxmf: LxmfFacade | None = None
    rns: RnsFacade | None = None
    storage_path: Path | None = None
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("samvada.plugin"))
    config: dict[str, Any] = field(default_factory=dict)
