"""Wires store, engine, plugins and the HTTP server together."""
from __future__ import annotations
import asyncio
import logging
import signal
from pathlib import Path

from aiohttp import web

from .api import create_app
from .auth import Access, TokenAccess
from .events import EventBus
from .pages import NodePages
from .pluginhost import PluginHost
from .store import Store

log = logging.getLogger("samvada")
LOOPBACK = ("127.0.0.1", "localhost", "::1")


class App:
    """Composition root: creates store, event bus, engine and plugin host and runs the HTTP server.
    Everything is injectable (engine, access) so tests can run the full API without a real Reticulum stack."""
    def __init__(self, storage_dir: Path, plugin_dirs: list[Path] | None = None, host: str = "127.0.0.1",
                 port: int = 8000, token: str | None = None, reticulum_config_dir: str | None = None,
                 engine=None, ui_dir: Path | None = None, access: Access | None = None) -> None:
        # Safety first: reachable from the network without a token would hand the identity to anyone.
        if host not in LOOPBACK and not token:
            raise ValueError("Binding to a non-loopback address requires an access token (--token).")
        # Optional web front end (e.g. samvada-web's dist/). The core only serves its files; it never depends on them.
        self.ui_dir = Path(ui_dir).resolve() if ui_dir else None
        if self.ui_dir and not (self.ui_dir / "index.html").is_file():
            raise ValueError(f"--ui-dir {self.ui_dir} has no index.html (expected a built web UI, e.g. samvada-web dist/).")
        self.storage_dir = Path(storage_dir)
        self.host_addr, self.port, self.token = host, port, token
        self.loopback_only = host in LOOPBACK
        # Who may use the API. Replaceable: pass another `Access` object (see auth.py).
        self.access: Access = access or TokenAccess(token, self.loopback_only)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.storage_dir / "samvada.db")
        self.bus = EventBus()
        # Pages of the hosted NomadNet node: one folder, shared by the API (editing) and the engine (serving).
        self.pages = NodePages(self.storage_dir / "pages")
        self.files = NodePages.for_files(self.storage_dir / "files")      # files offered for download
        if engine is None:
            from .engine import Engine  # imported late so tests can run without starting Reticulum
            engine = Engine(self.store, self.bus, self.storage_dir, reticulum_config_dir, pages=self.pages, files=self.files)
        self.engine = engine
        self.host = PluginHost(plugin_dirs or [], self.bus, self.store, self.engine,
                               data_dir=self.storage_dir / "plugin-data")

    async def run(self) -> None:
        """Start everything, serve until SIGINT/SIGTERM, then shut down in reverse order."""
        loop = asyncio.get_running_loop()
        self.engine.start(loop)
        self.host.start()
        runner = web.AppRunner(create_app(self))
        await runner.setup()
        await web.TCPSite(runner, self.host_addr, self.port).start()
        log.info("samvada listening on http://%s:%s", self.host_addr, self.port)
        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:  # Windows
                pass
        try:
            await stop.wait()
        finally:
            await runner.cleanup()
            self.engine.stop()
            self.store.close()
