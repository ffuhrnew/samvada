import asyncio

from conftest import PLUGINS, build_app, run


def test_discovery_and_default_off(tmp_path):
    app = build_app(tmp_path)
    app.host.start()
    assert not app.host.errors
    assert list(app.host.available) == ["ping"] and not app.host.active  # plugins are off by default
    assert app.host.sidebar() == []


def test_enable_page_action_route_and_disable(tmp_path):
    app = build_app(tmp_path)
    app.host.start()
    app.host.enable("ping")
    assert app.host.sidebar()[0]["path"] == "/"
    page = run(app.host.render_page("ping", "/"))
    assert page["children"][2]["type"] == "form"
    run(app.host.run_action("ping", "ping.run", {"hash": "c" * 32}))
    assert app.store.kv_get("ping", "history")[0][1] == "path known, 2 hops"
    ctx, fn, params = app.host.find_route("ping", "GET", "/" + "c" * 32)
    assert params == {"hash": "c" * 32}
    app.host.disable("ping")
    assert app.host.sidebar() == [] and app.store.get_setting("plugins_enabled") == []


def test_enabled_state_survives_restart(tmp_path):
    app = build_app(tmp_path); app.host.start(); app.host.enable("ping")
    app2 = build_app(tmp_path); app2.host.start()
    assert "ping" in app2.host.active


def test_broken_plugin_does_not_stop_the_core(tmp_path):
    from samvada.pluginhost import PluginHost
    bad = tmp_path / "plugins" / "bad"; bad.mkdir(parents=True)
    (bad / "plugin.json").write_text('{"name": "bad"}'); (bad / "plugin.py").write_text("")
    app = build_app(tmp_path)
    host = PluginHost([tmp_path / "plugins", PLUGINS], app.bus, app.store, app.engine)
    host.discover()
    assert len(host.errors) == 1 and list(host.available) == ["ping"]


def test_event_and_announce_handlers_follow_activation(tmp_path):
    from samvada.plugin import Plugin
    from samvada.loader import LoadedPlugin
    seen = []
    p = Plugin("t")
    p.on("lxmf.received")(lambda ctx, e: seen.append(("msg", e["x"])))
    p.announce_handler("my.aspect")(lambda ctx, e: seen.append(("ann", e["aspect"])))
    app = build_app(tmp_path)
    app.host.available["t"] = LoadedPlugin({"name": "t", "version": "1", "api": 1}, p, "test")
    app.host.activate("t")
    assert app.engine.watched == {"my.aspect": 1}

    async def go():
        await app.bus.emit("lxmf.received", {"x": 1})
        await app.bus.emit("announce.received", {"aspect": "my.aspect"})
        await app.bus.emit("announce.received", {"aspect": "other"})
    run(go())
    assert seen == [("msg", 1), ("ann", "my.aspect")]
    app.host.deactivate("t")
    seen.clear(); run(go())
    assert seen == [] and app.engine.watched == {"my.aspect": 0}


def test_failing_handler_does_not_break_other_handlers(tmp_path):
    app = build_app(tmp_path); got = []
    app.bus.subscribe("e", lambda p: 1 / 0)
    app.bus.subscribe("e", lambda p: got.append(1))
    run(app.bus.emit("e", {}))
    assert got == [1]
