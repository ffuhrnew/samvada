# samvada plugin API v1 (draft)

A plugin is a folder with two files. It runs **inside** the core process with the rights of the core, so enable only
plugins you trust. Plugins are found in the plugin folders (`--plugin-dir`, repeatable) and in the Python entry-point
group `samvada.plugins`. They are off until enabled (`POST /api/v1/plugins/{name}/enable`).

    my-plugin/
      plugin.json     name, version, api, title, description, permissions
      plugin.py       defines `plugin = Plugin("my-plugin")`

## plugin.json
| Field | Meaning |
|---|---|
| `name` | unique, becomes part of URLs |
| `version` | your plugin's version |
| `api` | must equal the core's `plugin_api` (currently `1`), otherwise the core refuses to load it and lists the reason in `errors` |
| `title`, `description` | shown in plugin lists |
| `permissions` | what you intend to use, e.g. `rns.path`. Informational today; **not enforced yet** |

## plugin.py
    from samvada import ui
    from samvada.plugin import Plugin
    plugin = Plugin("my-plugin")

| Decorator | Purpose |
|---|---|
| `@plugin.page(path, title, icon)` | a page for the sidebar; return `ui.Page(...)` |
| `@plugin.action(id)` | handler for a form (`ui.Form(action=id)`); gets the form values |
| `@plugin.route(method, path)` | own HTTP endpoint at `/api/v1/plugins/<name>/api<path>`; path may contain `{param}` |
| `@plugin.on(event)` | react to a core or plugin event (`announce.received`, `lxmf.received`, ...) |
| `@plugin.announce_handler(aspect)` | called for announces of a Reticulum aspect (the core starts listening for it) |

Handlers may be plain functions or `async`. A handler that raises never breaks the core; the error is logged.
All handlers get `ctx` first.

## ctx
| Member | Use |
|---|---|
| `ctx.kv.get/set/delete/keys` | small persistent JSON storage of the plugin |
| `ctx.lxmf` | `address`, `send(dest, content, title, method)`, `conversations()`, `messages(peer)`, `announces(aspect, q, limit)` |
| `ctx.rns` | `has_path(dest)`, `request_path(dest)`, `hops_to(dest)` |
| `ctx.bus` | emit your own events: `await ctx.bus.emit("my-plugin.something", {...})` |
| `ctx.storage_path` | a folder of your own for files |
| `ctx.log` | a logger |

## Declarative UI (`samvada.ui`)
Pages are trees of nodes; every front end draws them itself, so one plugin shows up in the web, text and any other UI.
Front ends ignore node types and keys they do not know, so nodes can be added later without breaking old front ends.

| Node | Shape |
|---|---|
| `Heading(text)`, `Text(text)`, `Micron(source)` | text blocks |
| `Table(columns, rows)` | a table |
| `KeyValue([(key, value), ...])` | labelled facts |
| `Bullets([text, ...])` | a plain list |
| `Progress(value 0..1 or None, label)` | a progress bar |
| `Divider()` | a separator |
| `Button(label, action, values)` | runs `@plugin.action(action)` with `values`, no form needed |
| `Form(action, fields, submit)` | a form; the action gets the values by field name |
| `Field(name, label, kind, options, default, help)` | `kind`: `text`, `number`, `multiline`, `password`, `checkbox`, `select` (options: strings or `(value, label)` pairs, sent as `[{"value","label"}]`) |
| `Page(title, children, refresh_seconds)` | `refresh_seconds > 0`: the front end reloads the page that often |

The JSON form of a page is `GET /api/v1/plugins/{name}/page`.

## Own identity and full Reticulum access
- `ctx.rns.identity()` is the plugin's **own** `RNS.Identity` (created on first use, stored in the plugin's folder, mode 600),
  separate from the core's, so a plugin can have its own address.
- `ctx.rns.lib` is the `RNS` module. Use it for anything the helpers do not cover: your own destinations (aspects of your
  choice), links, request handlers, resources. Plugins run inside the core process, so this is the real Reticulum instance.
- `@plugin.on_stop` registers a plain function `fn(ctx)` that runs when the plugin is disabled; close your links and
  deregister your destinations there.
- `ctx.rns.announce()` asks the core to announce; the core emits `announce.sent` after every announce (`@plugin.on("announce.sent")`).

## Not available yet
Enforced permissions, hot-reloading a changed plugin without a restart, plugin-provided front end code (by design: UIs
come only from nodes).

## Example and testing
`src/samvada/example_plugins/ping/` (also reachable as `plugins/ping/`) is a complete small plugin (page, form, action, route).
To test your plugin or front end without Reticulum use `samvada.testing`: `build_app(tmp_path, plugin_dirs=[...])` gives a real
core (store, API, plugin host) with a fake engine; `EXAMPLE_PLUGINS` is the folder with the bundled example plugins.
