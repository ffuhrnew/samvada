"""The public test helpers must keep working for other projects (front ends, plugins)."""
from aiohttp.test_utils import TestClient, TestServer

from samvada.api import create_app
from samvada.testing import EXAMPLE_PLUGINS, KNOWN_PEER, build_app, run


def test_example_plugin_ships_inside_the_package():
    assert (EXAMPLE_PLUGINS / "ping" / "plugin.json").is_file()


def test_fake_core_serves_the_real_api(tmp_path):
    async def go():
        core = build_app(tmp_path)
        core.host.start()
        async with TestClient(TestServer(create_app(core))) as c:
            assert (await (await c.get("/api/v1/status")).json())["display_name"] == "Tester"
            names = [p["name"] for p in (await (await c.get("/api/v1/plugins")).json())["plugins"]]
            assert "ping" in names
            r = await c.post(f"/api/v1/conversations/{KNOWN_PEER}/messages", json={"content": "hi"})
            assert r.status == 201 and core.engine.sent[0]["content"] == "hi"
            r = await c.post(f"/api/v1/conversations/{'d' * 32}/messages", json={"content": "hi"})
            assert r.status == 409          # no path to this destination, like the real engine
    run(go())
