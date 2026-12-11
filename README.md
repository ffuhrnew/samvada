# samvada

A Reticulum / LXMF client with a deliberately small core and a plugin system
that external developers can use without touching the core.

- **Core** does what the NomadNet text client does: LXMF conversations, announce list,
  hosting a NomadNet node (pages), Micron page browser, directory/favourites, propagation node handling, identity and settings.
- **Everything else** (interface editor, audio calls, network visualiser, ping, maps, RNode flasher, ...) is a plugin.
- **Three front ends, one API:** web (browser), text UI (terminal), desktop app (Linux, macOS, Windows).

Status: version 0.1.0. The core (identity, LXMF messaging, announces, propagation, hosted node with pages and files,
page browser with cache, transfer progress and abort, plugin host, sidecar mode) is done; the HTTP/WebSocket API v1 is frozen
(current minor 1.1.0, additive changes only). Front ends and plugins live in their own repos. See [CHANGELOG.md](CHANGELOG.md)
and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run the core

    python -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    samvada --storage-dir ./storage        # API on http://127.0.0.1:8000/api/v1/status

Uses Reticulum (RNS 1.6.2) with your normal config in `~/.reticulum`, or `--reticulum-config-dir`.
Binding to anything but loopback needs `--token`. Plugins are found in `./plugins` (`--plugin-dir`, repeatable)
and are off until you enable them: `curl -X POST -H 'Content-Type: application/json' localhost:8000/api/v1/plugins/ping/enable`.

Note: since RNS 1.6 every new identity has to compute a proof-of-work stamp before its first announce goes out.
The core requests the first announce right at startup; it goes out when the stamp is ready (seconds to a few
minutes on small boards, once per identity) and `GET /api/v1/status` then shows `announce_ready`. Other nodes can only message you after they have seen that first announce.

Front ends are separate repos and talk to the core only through its API:
[samvada-tui](https://github.com/ffuhrnew/samvada-tui) (terminal) and
[samvada-web](https://github.com/ffuhrnew/samvada-web) (browser). To serve the web UI from the core, point it at a built
`dist/` folder: `samvada --ui-dir /path/to/samvada-web/dist` (or env `SAMVADA_UI_DIR`). The page itself is public,
every API call needs the token.

Testing your own front end or plugin: `samvada.testing` (a real core with a fake engine, no Reticulum needed), see its docstring.

Tests: `pytest` (includes an end-to-end test with two real nodes over a local TCP link; skip it with `SAMVADA_SKIP_E2E=1`).

## Write a plugin

Copy `plugins/ping/`, edit `plugin.json` and `plugin.py`. A plugin is one Python file:

    from samvada.plugin import Plugin
    from samvada import ui

    plugin = Plugin("hello")

    @plugin.page("/", title="Hello")
    async def page(ctx):
        return ui.Page("Hello", [ui.Text("It works in the web, text and desktop UI.")])

## License

Apache-2.0, see `LICENSE` and `NOTICE`. samvada builds on Reticulum and LXMF by Mark Qvist and shares the
spirit of the Reticulum License (not for systems designed to harm people, not as AI/ML training data).
We ask everyone who builds on samvada to respect that; it is a request, not a condition of the Apache License.
Reticulum itself stays under its own license.

See also [docs/sidecar.md](docs/sidecar.md) for running the core as a sidecar of a desktop app.
See [docs/install.md](docs/install.md) for installable packages (.deb, setup .exe, .pkg/.dmg).
