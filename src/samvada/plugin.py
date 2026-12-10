"""The public plugin SDK. A plugin is one Python file that creates a `Plugin`
object called `plugin` and registers handlers with decorators."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Registration:
    routes: list[tuple[str, str, Callable]] = field(default_factory=list)   # method, path, fn
    events: list[tuple[str, Callable]] = field(default_factory=list)        # event name, fn
    pages: list[tuple[str, str, str, Callable]] = field(default_factory=list)  # path, title, icon, fn
    actions: dict[str, Callable] = field(default_factory=dict)              # form actions
    announce: list[tuple[str, Callable]] = field(default_factory=list)      # RNS aspect, fn
    stop: list[Callable] = field(default_factory=list)                      # called when the plugin is disabled


class Plugin:
    def __init__(self, name: str) -> None:
        self.name = name
        self.reg = Registration()

    def route(self, method: str, path: str):
        def deco(fn):
            self.reg.routes.append((method.upper(), path, fn)); return fn
        return deco

    def on(self, event: str):
        def deco(fn):
            self.reg.events.append((event, fn)); return fn
        return deco

    def page(self, path: str, title: str, icon: str = "puzzle"):
        def deco(fn):
            self.reg.pages.append((path, title, icon, fn)); return fn
        return deco

    def action(self, action_id: str):
        def deco(fn):
            self.reg.actions[action_id] = fn; return fn
        return deco

    def announce_handler(self, aspect: str):
        def deco(fn):
            self.reg.announce.append((aspect, fn)); return fn
        return deco

    def on_stop(self):
        """Register a plain (non-async) function `fn(ctx)` that runs when the plugin is disabled.
        Use it to close links and deregister destinations your plugin created through `ctx.rns.lib`."""
        def deco(fn):
            self.reg.stop.append(fn); return fn
        return deco
