# Architecture draft (v0.1)

## 1. Goals

1. Small core: only what the NomadNet text client does, nothing more.
2. Plugins are easy for third parties: one folder, one Python file, no rebuild of the app.
3. One engine, three front ends: browser, terminal, desktop. A plugin written once shows up in all three.
4. Everything is written from scratch. The web front end aims for a familiar look and feel (similar to reticulum-meshchat), but no source code, assets or texts are copied from it.

Non-goals (for now): replacing the Python Reticulum stack, mobile apps, hosting NomadNet nodes.

## 2. Layers

    +-----------+  +-----------+  +--------------------+
    |  Web UI   |  |  Text UI  |  |  Desktop window    |
    |  (Vue 3)  |  | (Textual) |  |  (shell around Web)|
    +-----+-----+  +-----+-----+  +---------+----------+
          |              |                  |
          +------- HTTP + WebSocket API ----+     (local socket for the text UI)
                         |
                 +-------+--------+
                 |      Core      |  conversations, announces, pages, directory,
                 |  (Python 3.10+)|  propagation, identity, settings, plugin host
                 +---+--------+---+
                     |        |
                 RNS + LXMF   SQLite (per identity)
                     |
                  plugins  (python files, optional web modules)

The core runs headless as a daemon. Every front end is a client of the same API.
"Desktop" starts the daemon and shows the web UI in a window; the choice of window shell
(Electron vs. Tauri) is open, see section 9.

## 3. Core scope (= NomadNet text client)

| Area | Content |
|---|---|
| Conversations | LXMF send/receive, delivery state, unread, attachments (image, file, audio) |
| Network | Live announce list (peers, nodes, propagation nodes), filter, search |
| Browser | NomadNet pages as Micron, links, forms, file download, identify |
| Directory | Saved peers/nodes, custom display names, favourites |
| Propagation | Choose preferred node, sync, optional local propagation node |
| Identity & settings | Display name, announce interval, identity import/export |

Not in core: Reticulum interface editing (lives in the Reticulum config; a plugin may offer a UI),
calls, visualiser, ping, maps, tools.

## 4. Public API (versioned, `/api/v1`)

REST for requests, one WebSocket (`/ws`) for events. Sketch:

    GET    /api/v1/conversations
    GET    /api/v1/conversations/{hash}/messages
    POST   /api/v1/conversations/{hash}/messages
    GET    /api/v1/announces?aspect=&q=
    GET    /api/v1/pages/{hash}/{path}          (fetch a NomadNet page)
    GET/PUT /api/v1/directory
    GET    /api/v1/plugins                      (list, enabled state, sidebar entries)
    POST   /api/v1/plugins/{name}/actions/{id}  (form actions)

WebSocket events: `lxmf.received`, `lxmf.state`, `announce.received`, `config.changed`, `plugin.page.invalidate`.
Binding: loopback only by default; any other bind requires a token.

## 5. Plugin system

### 5.1 Packaging
- **Folder plugin:** `plugins/<name>/plugin.json` + `plugin.py` (+ optional `web/` directory).
- **pip plugin:** a package registering the entry-point group `samvada.plugins`.
- `samvada plugin new <name>` scaffolds a working folder plugin (planned, M6).

### 5.2 Manifest (`plugin.json`)

    { "name": "ping", "version": "0.1.0", "api": 1,
      "title": "Ping", "description": "...", "permissions": ["rns.path"] }

`api` is the plugin API version it was written for. The core refuses plugins whose `api` it does not support.

### 5.3 Python SDK

    plugin = Plugin("name")
    @plugin.route("GET", "/x")            # HTTP route under /api/v1/plugins/<name>/x
    @plugin.on("lxmf.received")           # core or plugin events
    @plugin.announce_handler("lxmf.delivery")
    @plugin.page("/", title=..., icon=...)  # returns a declarative ui.Page
    @plugin.action("id")                  # target of form submits

Handlers receive `ctx` first: config, event bus, and (from M1) `ctx.lxmf`, `ctx.rns`, `ctx.db`, `ctx.storage_path`, `ctx.log`.
Plugin database tables are prefixed `plg_<name>_`. Plugins never import core internals.

### 5.4 Declarative UI (works in all three front ends)
Pages are built from nodes: `Heading`, `Text`, `Micron`, `Table`, `Form`/`Field`, (later `Button`, `KeyValue`, `List`).
Each front end renders them natively, so no JavaScript is needed for ordinary plugins.

### 5.5 Optional custom web UI
A plugin may ship `web/index.js` (an ES module, prebuilt by the author) that registers custom
components via `host.addRoute()` / `host.addSidebarItem()`. This is loaded at runtime, so the host is never rebuilt.
The text UI shows such pages as "open in browser".

### 5.6 Safety, honestly stated
Python plugins run in-process and cannot be sandboxed. `permissions` are declarations shown to the user
on first enable, not enforcement. Plugins are therefore installed and enabled explicitly (off by default),
errors in a plugin are caught and never stop the core, and the docs say clearly: only install plugins you trust.
A later option is running plugins as separate processes that speak the same HTTP/WebSocket API.

## 6. Storage
- `<storage>/identities/<hash>/` with SQLite database and LXMF router data (same idea as reticulum-meshchat).
- Plain SQL migrations with a schema version, no heavy ORM.
- Import of an existing reticulum-meshchat database is a possible later plugin.

## 7. Front ends
- **Web:** Vue 3 + Vite, own components and own assets, a layout familiar to meshchat users, talking to the new API.
- **Text:** Textual app, same API, local socket. Micron renderer for pages.
- **Desktop:** window shell that launches the core and loads the web UI; packaged with PyInstaller/Nuitka for the core.

## 8. Milestones
- **M0** skeleton, plugin loader, example plugin, tests (this commit)
- **M1** core on RNS/LXMF: identity, send/receive, SQLite, API + WebSocket
- **M2** web UI: conversations + announce list
- **M3** NomadNet browser with Micron
- **M4** text UI
- **M5** desktop wrapper + CI builds for Linux, macOS, Windows
- **M6** plugin docs, template, `samvada plugin new`
- **M7** ports as plugins: interfaces, ping, calls, visualiser

## 9. Open questions
1. (decided) Project name: samvada.
2. Desktop shell: Electron (identical rendering everywhere, larger, newer OS requirements) vs. Tauri (small, system webview). Minimum macOS version?
3. Plugin enablement UX: first-run consent screen vs. config file only.
4. Whether the API should be wire-compatible with reticulum-meshchat for a while.
