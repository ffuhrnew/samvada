"""Core application object (skeleton). Real Reticulum/LXMF wiring arrives in M1."""
from __future__ import annotations
from pathlib import Path

from .context import Context
from .events import EventBus
from .loader import LoadedPlugin, discover


class App:
    def __init__(self, plugin_dirs: list[Path]) -> None:
        self.bus = EventBus()
        self.plugins: list[LoadedPlugin] = []
        self.errors: list[str] = []
        self.pages: dict[str, tuple[str, str, object, Context]] = {}
        self._plugin_dirs = plugin_dirs

    def start(self) -> None:
        self.plugins, self.errors = discover(self._plugin_dirs)
        for lp in self.plugins:
            ctx = Context(plugin_name=lp.manifest["name"], bus=self.bus)
            for event, fn in lp.plugin.reg.events:
                self.bus.subscribe(event, lambda payload, fn=fn, ctx=ctx: fn(ctx, payload))
            for path, title, icon, fn in lp.plugin.reg.pages:
                self.pages[f"/p/{lp.manifest['name']}{path}"] = (title, icon, fn, ctx)

    def sidebar(self) -> list[dict]:
        """What every front end shows as plugin entries."""
        return [{"path": p, "title": t, "icon": i} for p, (t, i, _, _) in self.pages.items()]
