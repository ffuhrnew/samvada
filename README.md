# samvada

A Reticulum / LXMF client with a deliberately small core and a plugin system
that external developers can use without touching the core.

- **Core** does what the NomadNet text client does: LXMF conversations, announce list,
  Micron page browser, directory/favourites, propagation node handling, identity and settings.
- **Everything else** (interface editor, audio calls, network visualiser, ping, maps, RNode flasher, ...) is a plugin.
- **Three front ends, one API:** web (browser), text UI (terminal), desktop app (Linux, macOS, Windows).

Status: M1 done; first versions of the web UI (M2) and the text UI (M4). The core daemon (identity, LXMF messaging, announces, propagation, API, plugin host) works;
the web, text and desktop front ends are next. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run the core

    python -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    samvada --storage-dir ./storage        # API on http://127.0.0.1:8000/api/v1/status

Uses Reticulum (RNS 1.6.2) with your normal config in `~/.reticulum`, or `--reticulum-config-dir`.
Binding to anything but loopback needs `--token`. Plugins are found in `./plugins` (`--plugin-dir`, repeatable)
and are off until you enable them: `curl -X POST -H 'Content-Type: application/json' localhost:8000/api/v1/plugins/ping/enable`.

Note: since RNS 1.6 every new identity has to compute a proof-of-work stamp before its first announce goes out.
That can take from seconds to a few minutes (longer on small boards) and happens only once; `GET /api/v1/status`
shows `announce_ready`. Other nodes can only message you after they have seen that first announce.

Tests: `pytest` (includes an end-to-end test with two real nodes over a local TCP link; skip it with `SAMVADA_SKIP_E2E=1`).

## Web UI

Start the core and open <http://127.0.0.1:8000/>. Messages, network list, settings with plugin switches, and one entry in
the sidebar per enabled plugin page. The built UI ships inside the Python package, so Node is only needed to change it:

    cd web && npm install && npm run build      # output goes to src/samvada/webui
    npm run dev                                 # dev server with proxy to a core on port 8000

With `--token` the page itself loads without it, asks for the token, and sends it with every API call.

## Text UI

    pip install -e ".[tui]"
    samvada-tui --url http://127.0.0.1:8000        # --token or SAMVADA_TOKEN if the core needs one

Conversations (F1), network/announce list (F2), settings with the plugin switches (F3); every enabled plugin
page gets its own tab. Ctrl+N new conversation, Ctrl+E rename, Ctrl+X delete, Ctrl+A announce, Ctrl+S save node
to the directory, Ctrl+Q quit. Micron pages are rendered (links, colours, headings); the NomadNet page browser
itself follows in M3.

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
