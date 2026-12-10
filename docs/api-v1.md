# samvada core API v1 (draft)

This is the contract between the core and everything that talks to it: front ends, scripts, bots, plugins' own clients.
You do not need to read the core's source. The machine-readable part is [`openapi.json`](openapi.json);
this page holds the rules that a schema cannot say. Status: **draft**, it is frozen as `1.0.0` when the
planned core features (hosted node, page browser, see below) are in.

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

Plugins may emit more events with their own names (`<plugin>.<what>`); they arrive on the same stream.
Events are hints, not a log: after a reconnect, reload the lists you show.

## First announce
A new identity computes a proof-of-work stamp (RNS 1.6) before it can announce; `status.announce_ready` shows when
it is done. The core announces automatically once, right after that. Other nodes can message you only after they saw it.

## Versioning rules
- The URL carries the major version (`/api/v1`). Inside v1 the core only **adds** (endpoints, optional fields, events).
- Removing or changing the meaning of anything needs `/api/v2`; v1 keeps running next to it for a transition time.
- `GET /api/v1/status` returns `version` (core, SemVer) and `plugin_api` (integer, see plugin-api-v1.md).
- The OpenAPI file's `info.version` is the API version, e.g. `1.0.0`; it changes with every addition (minor) or fix of the text (patch).

## Planned before the freeze (not in the draft yet)
- Two names: `display_name` (identity) and a hosted node name; the core hosts NomadNet pages and announces the node.
- Page browser: fetch a NomadNet page / file from a node (`/api/v1/pages/{node}/{path}`), forms, identify.
- Access check as a replaceable part of the core (token now, RNS identity later as a plugin).

## Writing a front end
A minimal client is about 30 lines: see [`examples/minimal_client.py`](../examples/minimal_client.py).
Your front end should only use what is described here. If you miss something, open an issue: the gap is a bug in this contract.
