# samvada

A Reticulum / LXMF client with a deliberately small core and a plugin system
that external developers can use without touching the core.

- **Core** does what the NomadNet text client does: LXMF conversations, announce list,
  Micron page browser, directory/favourites, propagation node handling, identity and settings.
- **Everything else** (interface editor, audio calls, network visualiser, ping, maps, RNode flasher, ...) is a plugin.
- **Three front ends, one API:** web (browser), text UI (terminal), desktop app (Linux, macOS, Windows).

Status: design phase. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Try the skeleton

    python -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]" && pytest

## Write a plugin

Copy `plugins/ping/`, edit `plugin.json` and `plugin.py`. A plugin is one Python file:

    from samvada.plugin import Plugin
    from samvada import ui

    plugin = Plugin("hello")

    @plugin.page("/", title="Hello")
    async def page(ctx):
        return ui.Page("Hello", [ui.Text("It works in the web, text and desktop UI.")])

## License

Reticulum License (the same terms as the Reticulum Network Stack: MIT plus two restrictions,
no use in systems designed to harm people and no use for AI/ML training data). See `LICENSE`.
