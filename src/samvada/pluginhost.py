"""Loads plugins, activates/deactivates them at runtime and dispatches their pages,
actions and routes. Plugins are discovered always but only run when enabled (off by default)."""
from __future__ import annotations
import inspect
import logging
from pathlib import Path
from typing import Any, Callable

from .context import Context, KV, LxmfFacade, RnsFacade
from .events import EventBus
from .loader import LoadedPlugin, discover
from .ui import Page

log = logging.getLogger("samvada.plugins")


class PluginNotActive(Exception):
    """Raised when a page, action or route of a plugin is requested while that plugin is disabled."""
    pass


class _Active:
    """Runtime state of one enabled plugin: its context plus what must be undone on disable."""
    def __init__(self, loaded: LoadedPlugin, ctx: Context) -> None:
        self.loaded, self.ctx = loaded, ctx
        self.unsubs: list[Callable[[], None]] = []
        self.watched: list[str] = []


def _match(template: str, path: str) -> dict[str, str] | None:
    """Match a request path against a route template such as "/items/{id}"; returns the {param: value} dict
    or None. Segment-wise and exact, no regexes, so plugin authors get predictable behaviour."""
    t = [x for x in template.strip("/").split("/") if x != ""]
    p = [x for x in path.strip("/").split("/") if x != ""]
    if len(t) != len(p):
        return None
    params: dict[str, str] = {}
    for a, b in zip(t, p):
        if a.startswith("{") and a.endswith("}"):
            params[a[1:-1]] = b
        elif a != b:
            return None
    return params


async def _maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


class PluginHost:
    """Owns every plugin's life cycle. All plugins found are *available*; only those the user enabled
    (persisted in the `plugins_enabled` setting) are *active*. Disabled plugins run no code at all."""
    def __init__(self, plugin_dirs: list[Path], bus: EventBus, store: Any, backend: Any,
                 data_dir: Path | None = None) -> None:
        self.dirs, self.bus, self.store, self.backend = plugin_dirs, bus, store, backend
        self.data_dir = data_dir
        self.available: dict[str, LoadedPlugin] = {}
        self.errors: list[str] = []
        self.active: dict[str, _Active] = {}

    # -- discovery & state ------------------------------------------------
    def discover(self) -> None:
        loaded, self.errors = discover(self.dirs)
        self.available = {lp.manifest["name"]: lp for lp in loaded}

    @property
    def enabled_names(self) -> list[str]:
        return list(self.store.get_setting("plugins_enabled", []))

    def start(self) -> None:
        """Called once at startup: discover plugins and re-activate the ones that were enabled before."""
        self.discover()
        for name in self.enabled_names:
            if name in self.available:
                self.activate(name)

    def enable(self, name: str) -> None:
        if name not in self.available:
            raise KeyError(name)
        names = self.enabled_names
        if name not in names:
            self.store.set_setting("plugins_enabled", names + [name])
        self.activate(name)

    def disable(self, name: str) -> None:
        self.store.set_setting("plugins_enabled", [n for n in self.enabled_names if n != name])
        self.deactivate(name)

    # -- activation ---------------------------------------------------------
    def activate(self, name: str) -> None:
        """Build the plugin's Context and wire its decorators (events, announce listeners) to the bus.
        Subscriptions are collected in `act.unsubs` so deactivate can undo exactly what was done here."""
        if name in self.active:
            return
        lp = self.available[name]
        storage = (self.data_dir / name) if self.data_dir else None
        if storage:
            storage.mkdir(parents=True, exist_ok=True)
        ctx = Context(plugin_name=name, bus=self.bus, kv=KV(self.store, name),
                      lxmf=LxmfFacade(self.store, self.backend), rns=RnsFacade(self.backend, storage),
                      storage_path=storage, log=logging.getLogger(f"samvada.plugin.{name}"))
        act = _Active(lp, ctx)
        reg = lp.plugin.reg
        for event, fn in reg.events:
            handler = (lambda payload, fn=fn: fn(ctx, payload))
            act.unsubs.append(self.bus.subscribe(event, handler))
        for aspect, fn in reg.announce:
            def handler(payload, fn=fn, aspect=aspect):
                if payload.get("aspect") == aspect:
                    return fn(ctx, payload)
            act.unsubs.append(self.bus.subscribe("announce.received", handler))
            self.backend.watch_aspect(aspect)
            act.watched.append(aspect)
        self.active[name] = act
        log.info("plugin %s enabled", name)

    def deactivate(self, name: str) -> None:
        """Reverse of activate. A failing on_stop is logged but must not keep the plugin half-enabled."""
        act = self.active.pop(name, None)
        if not act:
            return
        for fn in act.loaded.plugin.reg.stop:       # let the plugin clean up its own links and destinations first
            try:
                fn(act.ctx)
            except Exception:
                log.exception("on_stop of plugin %s failed", name)
        for unsub in act.unsubs:
            unsub()
        for aspect in act.watched:
            self.backend.unwatch_aspect(aspect)
        log.info("plugin %s disabled", name)

    # -- what front ends need -------------------------------------------------
    def listing(self) -> list[dict]:
        """For GET /plugins: every available plugin; pages are only listed for active ones."""
        out = []
        for name, lp in sorted(self.available.items()):
            m = lp.manifest
            out.append({"name": name, "version": m["version"], "title": m.get("title", name),
                        "description": m.get("description", ""), "permissions": m.get("permissions", []),
                        "enabled": name in self.active,
                        "pages": [{"path": p, "title": t, "icon": i}
                                  for p, t, i, _ in lp.plugin.reg.pages] if name in self.active else []})
        return out

    def sidebar(self) -> list[dict]:
        """Pages of all active plugins, flat; front ends use it to build their navigation."""
        return [{"plugin": n, "path": p, "title": t, "icon": i}
                for n, a in self.active.items() for p, t, i, _ in a.loaded.plugin.reg.pages]

    def _get(self, name: str) -> _Active:
        if name not in self.active:
            raise PluginNotActive(name)
        return self.active[name]

    async def render_page(self, name: str, path: str) -> dict:
        """Call a plugin page function and return its UI description as a plain dict (see ui.py)."""
        act = self._get(name)
        for p, title, _icon, fn in act.loaded.plugin.reg.pages:
            if p.strip("/") == path.strip("/"):
                page = await _maybe_await(fn(act.ctx))
                if isinstance(page, Page):
                    page = page.to_dict()
                page.setdefault("title", title)
                return page
        raise KeyError(path)

    async def run_action(self, name: str, action_id: str, values: dict) -> dict:
        """Run a button/form action. A Page result replaces the page in the front end, a dict is merged into
        the reply, anything else is just "ok"."""
        act = self._get(name)
        fn = act.loaded.plugin.reg.actions.get(action_id)
        if fn is None:
            raise KeyError(action_id)
        result = await _maybe_await(fn(act.ctx, values))
        if isinstance(result, Page):
            return {"ok": True, "page": result.to_dict()}
        if isinstance(result, dict):
            return {"ok": True, **result}
        return {"ok": True}

    def find_route(self, name: str, method: str, path: str):
        """Look up a custom HTTP route a plugin registered; returns (context, handler, params) or None."""
        act = self._get(name)
        for m, template, fn in act.loaded.plugin.reg.routes:
            params = _match(template, path)
            if m == method.upper() and params is not None:
                return act.ctx, fn, params
        return None
