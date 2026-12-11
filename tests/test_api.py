import pytest
from aiohttp.test_utils import TestClient, TestServer

from conftest import build_app, run
from samvada.api import create_app
from samvada.app import App

PEER, UNKNOWN = "c" * 32, "d" * 32


def with_client(tmp_path, fn, **kw):
    async def go():
        core = build_app(tmp_path, **kw)
        core.host.start()
        async with TestClient(TestServer(create_app(core))) as client:
            return await fn(client, core)
    return run(go())


def test_status_and_settings(tmp_path):
    async def t(c, core):
        s = await (await c.get("/api/v1/status")).json()
        assert s["address"] == "a" * 32 and s["plugin_api"] == 1 and s["announce_ready"] is True
        r = await c.patch("/api/v1/settings", json={"display_name": "Neo", "announce_interval_minutes": 30})
        assert (await r.json()) == {"display_name": "Neo", "announce_interval_minutes": 30}
        assert (await c.patch("/api/v1/settings", json={"announce_interval_minutes": -1})).status == 400
        assert (await c.patch("/api/v1/settings", json={"display_name": ""})).status == 400
    with_client(tmp_path, t)


def test_send_and_read_conversation(tmp_path):
    async def t(c, core):
        r = await c.post(f"/api/v1/conversations/{PEER}/messages", json={"content": "hello"})
        assert r.status == 201
        convs = await (await c.get("/api/v1/conversations")).json()
        assert convs[0]["peer"] == PEER and convs[0]["last_content"] == "hello"
        msgs = await (await c.get(f"/api/v1/conversations/{PEER}/messages")).json()
        assert [m["content"] for m in msgs] == ["hello"]
        assert (await (await c.post(f"/api/v1/conversations/{PEER}/read")).json()) == {"marked": 0}
        assert (await c.post(f"/api/v1/conversations/{UNKNOWN}/messages", json={"content": "x"})).status == 409
        assert (await c.post(f"/api/v1/conversations/nothex/messages", json={"content": "x"})).status == 400
        assert (await c.post(f"/api/v1/conversations/{PEER}/messages", json={"content": "  "})).status == 400
        assert (await c.post(f"/api/v1/conversations/{PEER}/messages",
                             json={"content": "x", "method": "carrier-pigeon"})).status == 400
        assert (await (await c.delete(f"/api/v1/conversations/{PEER}")).json()) == {"deleted": 1}
    with_client(tmp_path, t)


def test_directory_announces_propagation(tmp_path):
    async def t(c, core):
        core.store.upsert_announce(PEER, "lxmf.delivery", None, "Carol", 1)
        assert (await (await c.get("/api/v1/announces?aspect=lxmf.delivery&q=car")).json())[0]["display_name"] == "Carol"
        assert (await c.put(f"/api/v1/directory/{PEER}", json={"name": "C", "favourite": True})).status == 200
        assert (await (await c.get("/api/v1/directory")).json())[0]["name"] == "C"
        assert (await c.put(f"/api/v1/directory/{PEER}", json={"favourite": "yes"})).status == 400
        assert (await c.put("/api/v1/propagation", json={"node": PEER})).status == 200
        assert (await (await c.get("/api/v1/propagation")).json())["node"] == PEER
        assert (await c.put("/api/v1/propagation", json={"node": "zz"})).status == 400
        assert (await c.post("/api/v1/propagation/sync")).status == 200
    with_client(tmp_path, t)


def test_plugin_lifecycle_over_http(tmp_path):
    async def t(c, core):
        lst = await (await c.get("/api/v1/plugins")).json()
        assert lst["plugins"][0]["name"] == "ping" and not lst["plugins"][0]["enabled"]
        assert (await c.get("/api/v1/plugins/ping/page")).status == 404  # not active yet
        assert (await c.post("/api/v1/plugins/nope/enable")).status == 404
        assert (await c.post("/api/v1/plugins/ping/enable")).status == 200
        page = await (await c.get("/api/v1/plugins/ping/page?path=/")).json()
        assert page["title"] == "Ping"
        r = await c.post("/api/v1/plugins/ping/actions/ping.run", json={"hash": PEER})
        assert "path known" in (await r.json())["page"]["children"][0]["text"]
        assert (await c.post("/api/v1/plugins/ping/actions/none", json={})).status == 404
        r = await c.get(f"/api/v1/plugins/ping/api/{PEER}")
        assert (await r.json()) == {"hash": PEER, "has_path": True, "hops": 2}
        assert (await c.get("/api/v1/plugins/ping/api/short")).status == 400
        assert (await c.get("/api/v1/plugins/ping/api/a/b/c")).status == 404
        assert (await c.post("/api/v1/plugins/ping/disable")).status == 200
        assert (await c.get(f"/api/v1/plugins/ping/api/{PEER}")).status == 404
    with_client(tmp_path, t)


def test_websocket_forwards_events(tmp_path):
    async def t(c, core):
        ws = await c.ws_connect("/ws")
        assert (await ws.receive_json())["event"] == "hello"
        await core.bus.emit("lxmf.received", {"content": "yo"})
        assert (await ws.receive_json()) == {"event": "lxmf.received", "data": {"content": "yo"}}
        await ws.close()
    with_client(tmp_path, t)


def test_guard_blocks_drive_by_requests(tmp_path):
    async def t(c, core):
        url = f"/api/v1/conversations/{PEER}/messages"
        # a web page on another origin
        assert (await c.post(url, json={"content": "x"}, headers={"Origin": "http://evil.example"})).status == 403
        assert (await c.get("/ws", headers={"Origin": "http://evil.example"})).status == 403
        # a "simple" cross-site POST with a non-JSON content type
        assert (await c.post(url, data='{"content":"x"}', headers={"Content-Type": "text/plain"})).status == 415
        # DNS rebinding: wrong Host header
        assert (await c.get("/api/v1/status", headers={"Host": "evil.example"})).status == 403
    with_client(tmp_path, t)


def test_token_required_when_set(tmp_path):
    async def t(c, core):
        assert (await c.get("/api/v1/status")).status == 401
        assert (await c.get("/api/v1/status", headers={"Authorization": "Bearer s3cret"})).status == 200
        assert (await c.get("/api/v1/status?token=wrong")).status == 401
    with_client(tmp_path, t, token="s3cret")


def test_non_loopback_needs_token(tmp_path):
    from samvada.app import App
    with pytest.raises(ValueError):
        App(tmp_path / "s", [], host="0.0.0.0", engine=object())
    App(tmp_path / "s2", [], host="0.0.0.0", token="t", engine=object())


def _fake_ui(tmp_path):
    ui = tmp_path / "ui"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text("<html>samvada-web</html>")
    (ui / "assets" / "app.js").write_text("console.log(1)")
    return ui


def test_ui_dir_is_public_but_api_needs_token(tmp_path):
    async def t(c, core):
        r = await c.get("/")
        assert r.status == 200 and "samvada-web" in await r.text()
        assert (await c.get("/assets/app.js")).status == 200
        assert (await c.get("/assets/../index.html")).status != 200            # no escape from the folder
        assert (await c.get("/api/v1/status")).status == 401
        assert (await c.get("/api/v1/status", headers={"Authorization": "Bearer s3cret"})).status == 200
        assert (await c.post("/", json={})).status in (401, 405)               # only reads are public
    with_client(tmp_path, t, token="s3cret", host="127.0.0.1", ui_dir=_fake_ui(tmp_path))


def test_without_ui_dir_everything_needs_token(tmp_path):
    async def t(c, core):
        assert (await c.get("/")).status == 401
        assert (await c.get("/assets/app.js")).status == 401
    with_client(tmp_path, t, token="s3cret", host="127.0.0.1")


def test_ui_dir_must_contain_index(tmp_path):
    with pytest.raises(ValueError):
        App(tmp_path / "s", [], ui_dir=tmp_path, engine=object())


# ---- hosted node and page browser -------------------------------------------------------
def test_node_settings_and_pages(tmp_path):
    async def go():
        core = build_app(tmp_path)
        async with TestClient(TestServer(create_app(core))) as c:
            node = await (await c.get("/api/v1/node")).json()
            assert node == {"enabled": False, "name": "Test Node", "address": None}
            node = await (await c.patch("/api/v1/node", json={"name": " My Node ", "enabled": True})).json()
            assert node["name"] == "My Node" and node["enabled"] and node["address"]
            assert (await c.patch("/api/v1/node", json={"name": ""})).status == 400
            assert (await c.patch("/api/v1/node", json={"enabled": "yes"})).status == 400
            assert (await (await c.get("/api/v1/status")).json())["node"]["name"] == "My Node"
            # pages: write, list, read, delete; bad names never reach the file system
            assert (await c.put("/api/v1/node/pages/index.mu", json={"content": ">Hi"})).status == 200
            assert core.engine.pages_synced
            assert [p["name"] for p in await (await c.get("/api/v1/node/pages")).json()] == ["index.mu"]
            assert (await (await c.get("/api/v1/node/pages/index.mu")).json())["content"] == ">Hi"
            assert (await c.get("/api/v1/node/pages/nope.mu")).status == 404
            for bad in ("..%2Fx.mu", ".hidden.mu", "a.txt", "a b.mu"):
                assert (await c.put(f"/api/v1/node/pages/{bad}", json={"content": "x"})).status in (400, 404), bad
            assert (await c.put("/api/v1/node/pages/big.mu", json={"content": "x" * 300_000})).status == 413
            assert (await (await c.delete("/api/v1/node/pages/index.mu")).json())["deleted"] is True
    run(go())


def test_page_browser(tmp_path):
    node = "f" * 32

    async def go():
        core = build_app(tmp_path)
        core.engine.remote_pages[(node, "/page/index.mu")] = ">Remote hello".encode()
        async with TestClient(TestServer(create_app(core))) as c:
            r = await (await c.get(f"/api/v1/pages/{node}")).json()
            assert r == {"node": node, "path": "/page/index.mu", "content": ">Remote hello", "cached": False, "age": 0}
            assert (await c.get(f"/api/v1/pages/{node}?path=/page/none.mu")).status == 502
            assert (await c.get(f"/api/v1/pages/{'9' * 32}")).status == 409       # never announced
            assert (await c.get(f"/api/v1/pages/{node}?path=page/x.mu")).status == 400
            assert (await c.get("/api/v1/pages/nothex")).status == 400
            r = await c.post(f"/api/v1/pages/{node}", json={"path": "/page/index.mu", "fields": {"a": "1"}})
            assert r.status == 200 and core.engine.identified is False
            await c.get(f"/api/v1/pages/{node}?identify=1")
            assert core.engine.identified is True
            # files: a node answering with a file object is downloaded, never shown as a page
            from samvada.nomadnet import Fetched
            core.engine.remote_pages[(node, "/file/a b.txt")] = Fetched(b"data", "a b.txt")
            r = await c.get(f"/api/v1/files/{node}?path=/file/a b.txt")
            assert r.status == 200 and await r.read() == b"data"
            assert r.headers["Content-Disposition"] == 'attachment; filename="a b.txt"'
            assert (await c.get(f"/api/v1/pages/{node}?path=/file/a b.txt")).status == 502
            assert (await c.get(f"/api/v1/files/{node}")).status == 400            # path is required
    run(go())


def test_node_files(tmp_path):
    import base64

    async def go():
        core = build_app(tmp_path)
        core.files = __import__("samvada.pages", fromlist=["NodePages"]).NodePages.for_files(tmp_path / "files")
        async with TestClient(TestServer(create_app(core))) as c:
            b64 = base64.b64encode(b"\x00binary").decode()
            assert (await c.put("/api/v1/node/files/a b.bin", json={"content_base64": b64})).status == 200
            assert [f["name"] for f in await (await c.get("/api/v1/node/files")).json()] == ["a b.bin"]
            assert (await c.put("/api/v1/node/files/x.bin", json={"content_base64": "!!"})).status == 400
            assert (await c.put("/api/v1/node/files/.x", json={"content_base64": b64})).status in (400, 404)
            big = base64.b64encode(b"x" * 600_000).decode()
            assert (await c.put("/api/v1/node/files/big.bin", json={"content_base64": big})).status in (413, 400)
            assert (await (await c.delete("/api/v1/node/files/a b.bin")).json())["deleted"] is True
    run(go())
