# samvada core API v1

This is the contract between the core and everything that talks to it: front ends, scripts, bots, plugins' own clients.
You do not need to read the core's source. The machine-readable part is [`openapi.json`](openapi.json);
this page holds the rules that a schema cannot say. Status: **v1, frozen since 1.0.0** (the current minor version is `info.version` in the OpenAPI file). From here on v1 only
grows (new endpoints, new optional fields, new event names); nothing is removed or changes meaning. A breaking change
would be a new `/api/v2`. Clients must ignore fields and events they do not know.

## Connecting
- HTTP + JSON under `/api/v1`, WebSocket at `/ws`. Default `127.0.0.1:8000`.
- Binding to another address requires a token. Send it as `Authorization: Bearer <token>`
  (WebSocket and plain links may use `?token=<token>`).
- Without a token the core only accepts loopback requests (Host `127.0.0.1`, `localhost`, `[::1]`).
- Requests with a foreign `Origin` header are refused (`cross_origin`). Request bodies must be `application/json`.
- If the core was started with `--ui-dir`, `GET /` and `GET /assets/*` are public (the page itself); everything else needs the token.
- The token travels in clear text over plain HTTP. Use it only in networks you trust or put TLS/a tunnel in front.

## Errors
Every error is `{"error": "<code>", "detail": "<optional text>"}` with a matching HTTP status.
Codes are stable, texts are not. Common: `unauthorized` (401), `cross_origin`/`bad_host` (403),
`invalid_json`, `invalid_hash`, `invalid_content`, `invalid_query` (400), `unknown_destination`, `cannot_send` (409),
`unknown_plugin`, `plugin_not_active`, `unknown_page`, `unknown_action`, `unknown_route` (404), `json_required` (415).

## Data conventions
- Hashes are 32 lowercase hex characters (16 bytes). Times are unix seconds (float).
- Lists are returned as JSON arrays; paging uses `limit` and `before` (messages) where documented.
- Unknown fields in requests are ignored; clients must ignore unknown fields in responses (so the core can add fields in v1).

## Events (`/ws`)
After connecting you receive `{"event": "hello", "data": {"address", "version"}}`, then every event of the core's bus as
`{"event": "<name>", "data": {...}}`. The server sends heartbeats; the client needs to send nothing.

| Event | Data | When |
|---|---|---|
| `announce.received` | `aspect`, `destination_hash`, `display_name`, `hops` | an announce was heard |
| `lxmf.received` | the message object (as in `GET .../messages`) | a message arrived |
| `lxmf.state` | `hash`, `state`, `peer` | delivery state of an outgoing message changed |
| `announce.sent` | `address`, `node` | the core sent its own announce |
| `transfer.progress` | `transfer`, `node`, `path`, `progress` (0..1) | a page or file fetched with `?transfer=<id>` is arriving |

Plugins may emit more events with their own names (`<plugin>.<what>`); they arrive on the same stream.
Events are hints, not a log: after a reconnect, reload the lists you show.

## First announce
Reticulum 1.6 stamps every announce with a proof-of-work. It only starts computing the stamp when an announce is
requested, so the core requests the first announce **right at startup**; Reticulum sends it by itself as soon as the stamp
is ready (seconds, on small boards minutes, once per identity). `status.announce_ready` turns true at that moment.
Other nodes can only message you after they have seen that announce. `POST /api/v1/announce` announces again.

## Two names, hosted node
A core has two names: `display_name` (the person; LXMF address, shown in chats; `PATCH /settings`) and the **node name**
of its NomadNet node (`PATCH /node`). They are announced separately. The node is off by default; when enabled it
serves the pages of `/api/v1/node/pages` (Micron files, names like `index.mu`; `index.mu` is created if missing) to anybody
who opens a link to it, and is announced with the other announces. `GET /node` returns `enabled`, `name` and the node's
destination `address`.

## Page browser
`GET /api/v1/pages/{node}?path=/page/index.mu` opens a page of a remote NomadNet node and returns its Micron text
(`content`). Links on pages are followed by calling it again with another node/path. `POST` sends form fields and link
variables (`{"path", "fields", "vars"}`, delivered to the node as `field_*` / `var_*` like NomadNet does). The call blocks
while Reticulum finds a route and opens a link (up to about a minute); errors: `unknown_destination` 409 (no announce
seen yet, a path request was sent, retry), `no_path` / `no_link` 504 (unreachable), `request_failed` / `bad_response` 502.
`&identify=1` / `"identify": true` makes the core tell the node who it is (Reticulum `link.identify`) before the request.
Files: `GET /api/v1/files/{node}?path=/file/name` downloads a file as a binary attachment (up to 10 MB, into memory).
**Cache:** plain page loads (no form fields, no variables) are remembered by the core. The answer then carries
`"cached": true` and `"age"` (seconds) and the node is not asked, which saves radio airtime. A page sets its own lifetime
with NomadNet's header line `#!c=<seconds>` (`0` = never keep); without it the default is 5 minutes. `refresh=1` forces
a new request. Form submissions and files are never cached.
**Progress and abort:** add `transfer=<id>` (your own id, `A-Za-z0-9_-`, up to 64 characters) to a page or file request.
While it runs you get `transfer.progress` events, and `DELETE /api/v1/transfers/{id}` aborts it: the original request
then ends with `409 cancelled`. Errors: `invalid_transfer` 400, `transfer_exists` 409 (id still in use).
Dynamic non-page answers other than files are not supported. The node side offers files from `/api/v1/node/files`
(`PUT` with `{"content_base64"}`, up to 500 kB each) at the request path `/file/<name>`.

## Versioning rules
- The URL carries the major version (`/api/v1`). Inside v1 the core only **adds** (endpoints, optional fields, events).
- Removing or changing the meaning of anything needs `/api/v2`; v1 keeps running next to it for a transition time.
- `GET /api/v1/status` returns `version` (core, SemVer) and `plugin_api` (integer, see plugin-api-v1.md).
- The OpenAPI file's `info.version` is the API version, e.g. `1.0.0`; it changes with every addition (minor) or fix of the text (patch).

## Planned before the freeze
- Access check as a replaceable part of the core (token now, RNS identity later as a plugin).
- Page browser: caching of pages, streaming of large files.

## Writing a front end
A minimal client is about 30 lines: see [`examples/minimal_client.py`](../examples/minimal_client.py).
Your front end should only use what is described here. If you miss something, open an issue: the gap is a bug in this contract.
