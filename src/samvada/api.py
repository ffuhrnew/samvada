"""HTTP + WebSocket API (/api/v1, /ws). All front ends use only this."""
from __future__ import annotations
import json
import re
import threading
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from aiohttp import web, WSMsgType

from . import PLUGIN_API_VERSION, __version__
import asyncio
import base64
import binascii

from .errors import BrowseError, UnknownDestination
from .pages import InvalidPageName, PageTooLarge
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


def _hash(request: web.Request, key: str) -> str:
    """A 32 hex character destination hash from the URL, validated, lowercase."""
    h = request.match_info[key].lower()
    if not HASH_RE.fullmatch(h):
        raise web.HTTPBadRequest(text=json.dumps({"error": "invalid_hash"}), content_type="application/json")
    return h


def _peer(request: web.Request) -> str:
    return _hash(request, "peer")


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
    denied = core.access.check(request, _is_public_ui(request, core))     # see auth.py; replaceable
    if denied:
        return err(401 if denied == "unauthorized" else 403, denied)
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
        "node": {"enabled": c.engine.node_enabled, "name": c.engine.node_name, "address": c.engine.node_address},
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


# ---- hosted NomadNet node (the core's second name) ---------------------------
def _node_info(c) -> dict:
    return {"enabled": c.engine.node_enabled, "name": c.engine.node_name, "address": c.engine.node_address}


@routes.get("/api/v1/node")
async def get_node(request):
    return web.json_response(_node_info(request.app[CORE_KEY]))


@routes.patch("/api/v1/node")
async def patch_node(request):
    """Rename the node and/or switch it on or off. A name change is announced with the next announce."""
    c = request.app[CORE_KEY]
    data = await body_json(request)
    if "name" in data:
        name = data["name"]
        if not isinstance(name, str) or not 0 < len(name.strip()) <= 100:
            return err(400, "invalid_node_name")
        c.engine.set_node_name(name.strip())
    if "enabled" in data:
        if not isinstance(data["enabled"], bool):
            return err(400, "invalid_request")
        c.engine.set_node_enabled(data["enabled"])
    return web.json_response(_node_info(c))


def _page_name(request: web.Request) -> str:
    name = request.match_info["name"]
    try:
        request.app[CORE_KEY].pages._path(name)        # validates the name, nothing else
    except InvalidPageName:
        raise web.HTTPBadRequest(text=json.dumps({"error": "invalid_page_name"}), content_type="application/json")
    return name


@routes.get("/api/v1/node/pages")
async def node_pages(request):
    return web.json_response(request.app[CORE_KEY].pages.listing())


@routes.get("/api/v1/node/pages/{name}")
async def node_page(request):
    name = _page_name(request)
    try:
        content = request.app[CORE_KEY].pages.read(name).decode("utf-8", "replace")
    except FileNotFoundError:
        return err(404, "unknown_page")
    return web.json_response({"name": name, "content": content})


@routes.put("/api/v1/node/pages/{name}")
async def put_node_page(request):
    c = request.app[CORE_KEY]
    name = _page_name(request)
    data = await body_json(request)
    if not isinstance(data.get("content"), str):
        return err(400, "invalid_content")
    try:
        c.pages.write(name, data["content"])
    except PageTooLarge:
        return err(413, "page_too_large")
    c.engine.pages_changed()                    # the running node must serve the new page right away
    return web.json_response({"ok": True})


@routes.delete("/api/v1/node/pages/{name}")
async def delete_node_page(request):
    c = request.app[CORE_KEY]
    deleted = c.pages.delete(_page_name(request))
    c.engine.pages_changed()
    return web.json_response({"deleted": deleted})


@routes.get("/api/v1/node/files")
async def node_files(request):
    return web.json_response(request.app[CORE_KEY].files.listing())


def _file_name(request: web.Request) -> str:
    name = request.match_info["name"]
    try:
        request.app[CORE_KEY].files._path(name)
    except InvalidPageName:
        raise web.HTTPBadRequest(text=json.dumps({"error": "invalid_file_name"}), content_type="application/json")
    return name


@routes.put("/api/v1/node/files/{name}")
async def put_node_file(request):
    """Offer a file for download from the node. The body carries the bytes as base64 text: {"content_base64": "..."}."""
    c = request.app[CORE_KEY]
    name = _file_name(request)
    data = await body_json(request)
    if not isinstance(data.get("content_base64"), str):       # the key is required; an empty body is not "an empty file"
        return err(400, "invalid_content")
    try:
        raw = base64.b64decode(data["content_base64"], validate=True)
    except (binascii.Error, TypeError, ValueError):
        return err(400, "invalid_content")
    try:
        c.files.write_bytes(name, raw)
    except PageTooLarge:
        return err(413, "file_too_large")
    c.engine.pages_changed()
    return web.json_response({"ok": True})


@routes.delete("/api/v1/node/files/{name}")
async def delete_node_file(request):
    c = request.app[CORE_KEY]
    deleted = c.files.delete(_file_name(request))
    c.engine.pages_changed()
    return web.json_response({"deleted": deleted})


# ---- page browser (NomadNet client) ----------------------------------------------
BROWSE_STATUS = {"no_path": 504, "no_link": 504, "request_failed": 502, "bad_response": 502, "cancelled": 409}
TRANSFER_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")     # client-chosen id of a transfer, used for progress and cancel


def _valid_path(path: Any) -> bool:
    return isinstance(path, str) and path.startswith("/") and len(path) <= 200 and path.isprintable()


async def _fetch(request: web.Request, path: str, fields, variables, identify: bool, file: bool,
                 transfer: str | None = None):
    """Run the blocking fetch in a worker thread. Returns (Fetched, None) or (None, error response).

    With a `transfer` id the client can follow the progress (`transfer.progress` events) and abort it
    (DELETE /api/v1/transfers/{id})."""
    c = request.app[CORE_KEY]
    node = _hash(request, "node")
    if not _valid_path(path):
        return None, err(400, "invalid_path")
    cancel = on_progress = None
    if transfer:
        if not TRANSFER_RE.fullmatch(transfer):
            return None, err(400, "invalid_transfer")
        if transfer in c.transfers:
            return None, err(409, "transfer_exists", "A transfer with this id is still running.")
        cancel = c.transfers[transfer] = threading.Event()
        loop = asyncio.get_running_loop()

        def on_progress(fraction: float) -> None:        # called from a Reticulum thread
            payload = {"transfer": transfer, "node": node, "path": path, "progress": round(fraction, 3)}
            asyncio.run_coroutine_threadsafe(c.bus.emit("transfer.progress", payload), loop)
    try:
        # fetch_page blocks while Reticulum opens a link (seconds), so it must not run in the event loop
        result = await asyncio.get_running_loop().run_in_executor(
            None, lambda: c.engine.fetch_page(node, path, fields, variables, identify, file,
                                              on_progress=on_progress, cancel=cancel))
        return result, None
    except UnknownDestination:
        return None, err(409, "unknown_destination",
                         "No announce from this node has been received yet. A path request was sent; try again shortly.")
    except BrowseError as exc:
        return None, err(BROWSE_STATUS.get(exc.code, 502), exc.code, exc.detail)
    finally:
        if transfer:
            c.transfers.pop(transfer, None)


async def _browse(request: web.Request, path: str, fields, variables, identify: bool,
                  refresh: bool = False, transfer: str | None = None) -> web.Response:
    c = request.app[CORE_KEY]
    node = _hash(request, "node")
    # Only plain page loads are cached; a form submission always goes to the node (see cache.py).
    key = c.page_cache.key(node, path, identify) if not fields and not variables else None
    if key and not refresh:
        hit = c.page_cache.get(key)
        if hit:
            body, age = hit
            return web.json_response({"node": node, "path": path, "content": body.decode("utf-8", "replace"),
                                      "cached": True, "age": round(age, 1)})
    result, error = await _fetch(request, path, fields, variables, identify, file=False, transfer=transfer)
    if error:
        return error
    if result.is_file:
        return err(502, "bad_response", "The node answered with a file; download it with /api/v1/files/{node}.")
    if key:
        c.page_cache.put(key, result.body)
    return web.json_response({"node": node, "path": path, "content": result.body.decode("utf-8", "replace"),
                              "cached": False, "age": 0})


def _truthy(value: Any) -> bool:
    return value is True or str(value).lower() in ("1", "true", "yes")


@routes.get("/api/v1/pages/{node}")
async def browse(request):
    """Open a page of a remote node: `?path=/page/index.mu` (default), `&identify=1` to tell the node who we are.
    Links on pages are followed by calling this again."""
    return await _browse(request, request.query.get("path", "/page/index.mu"), None, None,
                         _truthy(request.query.get("identify", "")), refresh=_truthy(request.query.get("refresh", "")),
                         transfer=request.query.get("transfer"))


@routes.post("/api/v1/pages/{node}")
async def browse_with_form(request):
    """Same, but sends form fields and link variables: {"path", "fields": {...}, "vars": {...}, "identify": bool}."""
    data = await body_json(request)
    fields, variables = data.get("fields"), data.get("vars")
    for part in (fields, variables):
        if part is not None and (not isinstance(part, dict) or len(part) > 50):
            return err(400, "invalid_request")
    return await _browse(request, data.get("path", "/page/index.mu"), fields, variables, _truthy(data.get("identify")),
                         refresh=_truthy(data.get("refresh")), transfer=data.get("transfer"))


@routes.get("/api/v1/files/{node}")
async def download(request):
    """Download a file of a remote node: `?path=/file/name`. The answer is the file itself (binary, up to 10 MB)."""
    result, error = await _fetch(request, request.query.get("path", ""), None, None,
                                 _truthy(request.query.get("identify", "")), file=True,
                                 transfer=request.query.get("transfer"))
    if error:
        return error
    # Name for the download: the one the node announced, else the last part of the path. Keep only safe characters.
    name = result.file_name or request.query["path"].rsplit("/", 1)[-1] or "download"
    name = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in name)[:100] or "download"
    return web.Response(body=result.body, content_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{name}"',
                                 "X-Content-Type-Options": "nosniff"})


@routes.delete("/api/v1/transfers/{id}")
async def cancel_transfer(request):
    """Abort a running page or file transfer that was started with `?transfer=<id>`. The request that carries
    the transfer then ends with error `cancelled`."""
    event = request.app[CORE_KEY].transfers.get(request.match_info["id"])
    if event is None:
        return err(404, "not_found")
    event.set()
    return web.json_response({"ok": True})


# ---- propagation ---------------------------------------------------------------
@routes.get("/api/v1/propagation")
async def propagation(request):
    return web.json_response(request.app[CORE_KEY].engine.propagation_status())


@routes.put("/api/v1/propagation")
async def set_propagation(request):
    data = await body_json(request)
    node = data.get("node")
    if node is not None and (not isinstance(node, str) or not HASH_RE.fullmatch(node.lower())):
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
