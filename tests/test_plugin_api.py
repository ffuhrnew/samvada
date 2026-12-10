"""The richer plugin API: UI nodes, plugin identity, stop hook."""
from samvada import ui
from samvada.plugin import Plugin
from samvada.testing import build_app, run


def test_ui_nodes_serialise():
    page = ui.Page("T", [
        ui.Heading("h"), ui.KeyValue([("Hops", 2)]), ui.Progress(0.5, "half"), ui.Bullets(["a"]), ui.Divider(),
        ui.Button("Go", "do", {"x": 1}),
        ui.Form("save", [ui.Field("mode", "Mode", "select", options=["a", ("b", "Bee")], default="a", help="pick"),
                         ui.Field("note", "Note", "multiline")], "Save"),
    ], refresh_seconds=5).to_dict()
    kinds = [c["type"] for c in page["children"]]
    assert kinds == ["heading", "keyvalue", "progress", "bullets", "divider", "button", "form"]
    assert page["refresh_seconds"] == 5
    assert page["children"][1]["items"] == [{"key": "Hops", "value": 2}]
    assert page["children"][5] == {"type": "button", "label": "Go", "action": "do", "values": {"x": 1}}
    mode = page["children"][6]["fields"][0]
    assert mode["options"] == [{"value": "a", "label": "a"}, {"value": "b", "label": "Bee"}]
    assert mode["default"] == "a" and mode["help"] == "pick"
    assert "refresh_seconds" not in ui.Page("x").to_dict()          # absent unless used


def test_plugin_identity_is_private_and_stable(tmp_path):
    from samvada.context import RnsFacade
    first = RnsFacade(object(), tmp_path).identity()
    again = RnsFacade(object(), tmp_path).identity()               # a new facade reads the same file
    assert first.hash == again.hash
    assert ((tmp_path / "identity").stat().st_mode & 0o777) == 0o600


def test_on_stop_runs_when_plugin_is_disabled(tmp_path):
    stopped = []
    plugin = Plugin("stopper")
    plugin.on_stop()(lambda ctx: stopped.append(ctx.plugin_name))
    from samvada.loader import LoadedPlugin
    app = build_app(tmp_path)
    app.host.available["stopper"] = LoadedPlugin(manifest={"name": "stopper", "version": "1"}, plugin=plugin, source="test")
    app.host.activate("stopper")
    app.host.deactivate("stopper")
    assert stopped == ["stopper"]
