"""Helpers for testing front ends and plugins against a real samvada core WITHOUT Reticulum.

Public and supported: front-end and plugin projects use this module in their own tests, so they never have to copy
core internals. Typical use (pytest):

    from aiohttp.test_utils import TestServer
    from samvada.api import create_app
    from samvada.testing import build_app, run

    async def go(tmp_path):
        core = build_app(tmp_path)               # a real core (store, API, plugin host) with a fake engine
        core.host.start()
        server = TestServer(create_app(core))    # serves the real HTTP/WebSocket API on a random port
        await server.start_server()
        ...                                      # point your front end at server.make_url("/")

    run(go(tmp_path))
"""
from __future__ import annotations
import asyncio
import time
from pathlib import Path
from typing import Any, Awaitable

from .errors import UnknownDestination

# Folder with the example plugins that ship inside the package (currently `ping`). Handy as a plugin directory in tests.
EXAMPLE_PLUGINS = Path(__file__).resolve().parent / "example_plugins"

# One destination every FakeEngine already "has a path to", so sending a message to it works out of the box.
KNOWN_PEER = "c" * 32


class FakeEngine:
    """Stands in for the real Engine: same methods the API and plugins use, but nothing touches the network.

    Everything it does is recorded (`sent`, `announced`, `requested`, ...), so tests can assert on it.
    """
    address = "a" * 32
    identity_hash = "b" * 32
    announce_ready = True

    def __init__(self, store: Any) -> None:
        self.store = store
        self.sent: list[dict] = []              # messages "sent" through send()
        self.watched: dict[str, int] = {}       # announce aspects plugins listen for -> number of listeners
        self.name = "Tester"
        self.known = {KNOWN_PEER}               # destinations with a known path; send() refuses all others
        self.node_name, self.node_enabled, self.node_address = "Test Node", False, None
        self.remote_pages: dict[tuple[str, str], bytes] = {}   # (node hash, path) -> page, for fetch_page()

    display_name = property(lambda self: self.name)

    # -- lifecycle (the real engine starts Reticulum here) ------------------
    def start(self, loop: asyncio.AbstractEventLoop) -> None: self.loop = loop
    def stop(self) -> None: pass

    # -- identity and announces ------------------------------------------------
    def set_display_name(self, name: str) -> None: self.name = name
    def announce(self) -> None: self.announced = True
    def watch_aspect(self, aspect: str) -> None: self.watched[aspect] = self.watched.get(aspect, 0) + 1
    def unwatch_aspect(self, aspect: str) -> None: self.watched[aspect] = self.watched.get(aspect, 1) - 1

    # -- hosted node and page browser --------------------------------------------
    def set_node_name(self, name: str) -> None: self.node_name = name
    def set_node_enabled(self, enabled: bool) -> None:
        self.node_enabled = enabled
        self.node_address = "e" * 32 if enabled else None
    def pages_changed(self) -> None: self.pages_synced = True
    def fetch_page(self, node_hash: str, path: str, fields: dict | None = None, variables: dict | None = None,
                   identify: bool = False, file: bool = False, on_progress=None, cancel=None):
        """Serves pages/files put into `remote_pages` (bytes, or a Fetched for files); records identify requests.
        Counts calls in `fetch_count` (to check caching) and reports 0.5 and 1.0 progress; a set `cancel` aborts."""
        self.fetch_count = getattr(self, "fetch_count", 0) + 1
        if cancel is not None and cancel.is_set():
            from .errors import BrowseError
            raise BrowseError("cancelled", "The transfer was cancelled.")
        if on_progress:
            on_progress(0.5); on_progress(1.0)
        from .errors import BrowseError
        from .nomadnet import Fetched
        self.identified = identify
        if not any(n == node_hash for n, _ in self.remote_pages):
            raise UnknownDestination(node_hash)
        try:
            item = self.remote_pages[(node_hash, path)]
        except KeyError:
            raise BrowseError("request_failed", "no such page")
        return item if isinstance(item, Fetched) else Fetched(item)

    # -- paths ----------------------------------------------------------------
    def has_path(self, h: str) -> bool: return h in self.known
    def request_path(self, h: str) -> None: self.requested = h
    def hops_to(self, h: str) -> int | None: return 2 if h in self.known else None

    # -- propagation ------------------------------------------------------------
    def set_propagation_node(self, h: str | None) -> None: self.store.set_setting("propagation_node", h)
    def sync_propagation(self) -> None: self.synced = True
    def propagation_status(self) -> dict:
        return {"node": self.store.get_setting("propagation_node"), "state": 0, "progress": 0.0}

    # -- messaging ---------------------------------------------------------------
    def send(self, destination_hash: str, content: str, title: str = "", method: str = "direct") -> dict:
        """Behaves like the real send(): unknown destination -> UnknownDestination (the API answers 409)."""
        if destination_hash not in self.known:
            raise UnknownDestination(destination_hash)
        msg = {"hash": f"{len(self.sent):064x}", "peer": destination_hash, "direction": "out", "source": self.address,
               "destination": destination_hash, "title": title, "content": content, "state": "outbound",
               "method": method, "timestamp": time.time()}
        self.store.add_message(msg)
        self.sent.append(msg)
        return msg


def build_app(tmp_path: Path, plugin_dirs: list[Path] | None = None, **kw: Any):
    """A real core `App` (SQLite store in `tmp_path`, event bus, plugin host, API) wired to a FakeEngine.

    `plugin_dirs` defaults to the bundled example plugins. Extra keyword arguments go to `App` (token, ui_dir, ...).
    """
    from .app import App
    app = App(Path(tmp_path) / "storage", plugin_dirs if plugin_dirs is not None else [EXAMPLE_PLUGINS],
              **kw, engine=object())     # placeholder, replaced right below because FakeEngine needs the store
    app.engine = FakeEngine(app.store)
    app.host.backend = app.engine
    return app


def run(coro: Awaitable[Any]) -> Any:
    """Run a coroutine to completion (so tests can stay plain functions)."""
    return asyncio.run(coro)
