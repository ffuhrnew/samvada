"""HTTP + WebSocket API (/api/v1, /ws). All front ends use only this."""
from __future__ import annotations
import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from aiohttp import web, WSMsgType

from . import PLUGIN_API_VERSION, __version__
from .errors import UnknownDestination
from .pluginhost import PluginNotActive

HASH_RE = re.compile(r"^[0-9a-f]{32}$")
METHODS = ("direct", "opportunistic", "propagated")
MAX_CONTENT = 100_000
CORE_KEY = web.AppKey("core", object)


def err(status: int, code: str, detail: str = "") -> web.Response:
    return web.json_response({"error": code, "detail": detail}, status=status)


async def body_json(request: web.Request) -> dict:
    try:
        data = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text=json.dumps({"error": "invalid_json"}), content_type="application/json")
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text=json.dumps({"error": "expected_object"}), content_type="application/json")
    return data


def _peer(request: web.Request) -> str:
    h = request.match_info["peer"].lower()
    if not HASH_RE.match(h):
        raise web.HTTPBadRequest(text=json.dumps({"error": "invalid_hash"}), content_type="application/json")
    return h


def _is_public_ui(request: web.Request, core) -> bool:
    """Reads of the web UI's own files need no token (the page asks for it); all data stays behind the token."""
    if getattr(core, "ui_dir", None) is None or request.method not in ("GET", "HEAD"):
        return False
    return request.path == "/" or request.path.startswith("/assets/")


@web.middleware
async def guard(request: web.Request, handler):
    """Token check, plus protection against drive-by requests from other web pages."""
    core = request.app[CORE_KEY]
    origin = request.headers.get("Origin")
    if origin and urlparse(origin).netloc != request.host:
        return err(403, "cross_origin")
    if core.token and not _is_public_ui(request, core):
        supplied = request.headers.get("Authorization", "").removeprefix("Bearer ").strip() \
            or request.query.get("token", "")
        if supplied != core.token:
            return err(401, "unauthorized")
    elif core.loopback_only and request.host.split(":")[0] not in ("127.0.0.1", "localhost", "[::1]"):
        return err(403, "bad_host")  # DNS rebinding protection
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.can_read_body \
            and not request.content_type == "application/json":
        return err(415, "json_required")
    try:
        return await handler(request)
    except web.HTTPException as exc:
        if exc.content_type == "application/json":
            raise
        return err(exc.status, exc.reason.lower().replace(" ", "_"))


routes = web.RouteTableDef()


@routes.get("/")
async def index(request):
    ui_dir = getattr(request.app[CORE_KEY], "ui_dir", None)
    if ui_dir is not None:
        # no-cache: the file names under /assets change with every build, index.html must not be stale
        return web.FileResponse(ui_dir / "index.html", headers={"Cache-Control": "no-cache"})
    return web.Response(text="samvada core is running (no web UI configured, see --ui-dir). API: /api/v1/status\n")


@routes.get("/api/v1/status")
async def status(request):
    c = request.app[CORE_KEY]
    return web.json_response({
        "version": __version__, "plugin_api": PLUGIN_API_VERSION,
        "address": c.engine.address, "identity_hash": c.engine.identity_hash,
        "display_name": c.engine.display_name, "announce_ready": c.engine.announce_ready,
        "plugins_active": sorted(c.host.active), "plugin_errors": c.host.errors})


# ---- settings & identity ------------------------------------------------
@routes.get("/api/v1/settings")
async def get_settings(request):
    c = request.app[CORE_KEY]
    return web.json_response({"display_name": c.engine.display_name,
                              "announce_interval_minutes": c.store.get_setting("announce_interval_minutes", 0)})


@routes.patch("/api/v1/settings")
async def patch_settings(request):
    c = request.app[CORE_KEY]
    data = await body_json(request)
    if "display_name" in data:
        name = data["display_name"]
        if not isinstance(name, str) or not 0 < len(name.strip()) <= 100:
            return err(400, "invalid_display_name")
        c.engine.set_display_name(name.strip())
    if "announce_interval_minutes" in data:
        v = data["announce_interval_minutes"]
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 1440:
            return err(400, "invalid_announce_interval")
        c.store.set_setting("announce_interval_minutes", v)
    return await get_settings(request)


@routes.post("/api/v1/announce")
async def announce(request):
    request.app[CORE_KEY].engine.announce()
    return web.json_response({"ok": True})


# ---- conversations ---------------------------------------------------------
@routes.get("/api/v1/conversations")
async def conversations(request):
    return web.json_response(request.app[CORE_KEY].store.conversations())


@routes.get("/api/v1/conversations/{peer}/messages")
async def messages(request):
    peer = _peer(request)
    try:
        limit = max(1, min(int(request.query.get("limit", 50)), 500))
        before = float(request.query["before"]) if "before" in request.query else None
    except ValueError:
        return err(400, "invalid_query")
    return web.json_response(request.app[CORE_KEY].store.messages(peer, limit, before))


@routes.post("/api/v1/conversations/{peer}/messages")
async def send_message(request):
    c = request.app[CORE_KEY]
    peer = _peer(request)
    data = await body_json(request)
    content, title, method = data.get("content"), data.get("title", ""), data.get("method", "direct")
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_CONTENT:
        return err(400, "invalid_content")
    if not isinstance(title, str) or len(title) > 1000 or method not in METHODS:
        return err(400, "invalid_request")
    try:
        msg = c.engine.send(peer, content, title, method)
    except UnknownDestination:
        return err(409, "unknown_destination",
                   "No announce from this destination has been received yet. A path request was sent; try again shortly.")
    except IOError as exc:
        return err(409, "cannot_send", str(exc))
    return web.json_response(msg, status=201)


@routes.post("/api/v1/conversations/{peer}/read")
async def mark_read(request):
    n = request.app[CORE_KEY].store.mark_read(_peer(request))
    return web.json_response({"marked": n})


@routes.delete("/api/v1/conversations/{peer}")
async def delete_conversation(request):
    n = request.app[CORE_KEY].store.delete_conversation(_peer(request))
    return web.json_response({"deleted": n})


# ---- network & directory -----------------------------------------------------
@routes.get("/api/v1/announces")
async def announces(request):
    try:
        limit = max(1, min(int(request.query.get("limit", 200)), 1000))
    except ValueError:
        return err(400, "invalid_query")
    return web.json_response(request.app[CORE_KEY].store.announces(
        request.query.get("aspect"), request.query.get("q"), limit))


@routes.get("/api/v1/directory")
async def directory(request):
    return web.json_response(request.app[CORE_KEY].store.contacts())


@routes.put("/api/v1/directory/{peer}")
async def put_contact(request):
    peer = _peer(request)
    data = await body_json(request)
    name, fav = data.get("name"), data.get("favourite", False)
    if (name is not None and (not isinstance(name, str) or len(name) > 100)) or not isinstance(fav, bool):
        return err(400, "invalid_request")
    request.app[CORE_KEY].store.put_contact(peer, name, fav)
    return web.json_response({"ok": True})


@routes.delete("/api/v1/directory/{peer}")
async def delete_contact(request):
    ok = request.app[CORE_KEY].store.delete_contact(_peer(request))
    return web.json_response({"deleted": ok})


# ---- propagation ---------------------------------------------------------------
@routes.get("/api/v1/propagation")
async def propagation(request):
    return web.json_response(request.app[CORE_KEY].engine.propagation_status())


@routes.put("/api/v1/propagation")
async def set_propagation(request):
    data = await body_json(request)
    node = data.get("node")
    if node is not None and (not isinstance(node, str) or not HASH_RE.match(node.lower())):
        return err(400, "invalid_hash")
    request.app[CORE_KEY].engine.set_propagation_node(node.lower() if node else None)
    return web.json_response({"ok": True})


@routes.post("/api/v1/propagation/sync")
async def sync_propagation(request):
    request.app[CORE_KEY].engine.sync_propagation()
    return web.json_response({"ok": True})


# ---- plugins -----------------------------------------------------------------------
@routes.get("/api/v1/plugins")
async def plugins(request):
    c = request.app[CORE_KEY]
    return web.json_response({"plugins": c.host.listing(), "sidebar": c.host.sidebar(), "errors": c.host.errors})


@routes.post("/api/v1/plugins/{name}/enable")
async def enable_plugin(request):
    try:
        request.app[CORE_KEY].host.enable(request.match_info["name"])
    except KeyError:
        return err(404, "unknown_plugin")
    return web.json_response({"ok": True})


@routes.post("/api/v1/plugins/{name}/disable")
async def disable_plugin(request):
    request.app[CORE_KEY].host.disable(request.match_info["name"])
    return web.json_response({"ok": True})


@routes.get("/api/v1/plugins/{name}/page")
async def plugin_page(request):
    try:
        page = await request.app[CORE_KEY].host.render_page(request.match_info["name"], request.query.get("path", "/"))
    except PluginNotActive:
        return err(404, "plugin_not_active")
    except KeyError:
        return err(404, "unknown_page")
    return web.json_response(page)


@routes.post("/api/v1/plugins/{name}/actions/{action}")
async def plugin_action(request):
    values = await body_json(request) if request.can_read_body else {}
    try:
        result = await request.app[CORE_KEY].host.run_action(
            request.match_info["name"], request.match_info["action"], values)
    except PluginNotActive:
        return err(404, "plugin_not_active")
    except KeyError:
        return err(404, "unknown_action")
    return web.json_response(result)


@dataclass
class PluginRequest:
    """What a plugin route handler receives."""
    method: str
    path: str
    params: dict
    query: dict
    _raw: web.Request

    async def json(self) -> Any:
        return await self._raw.json()


@routes.route("*", "/api/v1/plugins/{name}/api/{tail:.*}")
async def plugin_route(request):
    c = request.app[CORE_KEY]
    name, tail = request.match_info["name"], "/" + request.match_info["tail"]
    try:
        found = c.host.find_route(name, request.method, tail)
    except PluginNotActive:
        return err(404, "plugin_not_active")
    if found is None:
        return err(404, "unknown_route")
    ctx, fn, params = found
    result = fn(ctx, PluginRequest(request.method, tail, params, dict(request.query), request))
    if hasattr(result, "__await__"):
        result = await result
    if isinstance(result, web.StreamResponse):
        return result
    if isinstance(result, tuple) and len(result) == 2:
        return web.json_response(result[1], status=result[0])
    return web.json_response(result)


# ---- websocket ---------------------------------------------------------------------------
@routes.get("/ws")
async def websocket(request):
    c = request.app[CORE_KEY]
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    await ws.send_json({"event": "hello", "data": {"address": c.engine.address, "version": __version__}})

    async def forward(name: str, payload: dict) -> None:
        if not ws.closed:
            await ws.send_json({"event": name, "data": payload})

    unsub = c.bus.subscribe_all(forward)
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        unsub()
    return ws


def create_app(core) -> web.Application:
    app = web.Application(middlewares=[guard], client_max_size=2 * 1024 * 1024)
    app[CORE_KEY] = core
    app.add_routes(routes)
    ui_dir = getattr(core, "ui_dir", None)
    if ui_dir is not None and (ui_dir / "assets").is_dir():
        app.router.add_static("/assets", ui_dir / "assets")   # aiohttp refuses paths outside this folder
    return app
