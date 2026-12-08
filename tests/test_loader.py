import asyncio
from pathlib import Path

from samvada.app import App

PLUGINS = Path(__file__).resolve().parents[1] / "plugins"


def test_example_plugin_loads_and_shows_in_sidebar():
    app = App([PLUGINS])
    app.start()
    assert not app.errors
    assert [p.manifest["name"] for p in app.plugins] == ["ping"]
    assert app.sidebar()[0]["path"] == "/p/ping/"


def test_page_renders_to_plain_dict():
    app = App([PLUGINS]); app.start()
    _, _, fn, ctx = app.pages["/p/ping/"]
    page = asyncio.run(fn(ctx)).to_dict()
    assert page["title"] == "Ping"
    assert page["children"][1]["type"] == "form"


def test_broken_plugin_does_not_stop_the_core(tmp_path):
    bad = tmp_path / "bad"; bad.mkdir()
    (bad / "plugin.json").write_text('{"name": "bad"}')
    (bad / "plugin.py").write_text("")
    app = App([tmp_path, PLUGINS]); app.start()
    assert len(app.errors) == 1 and len(app.plugins) == 1
