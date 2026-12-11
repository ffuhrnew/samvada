# Security model (core 0.1)

What the core protects, against whom, and where the limits are. Tests: `tests/test_security.py`.

## Who may use the API
- **Token.** `Authorization: Bearer <token>` (WebSocket and links: `?token=`). Compared in constant time
  (`hmac.compare_digest`, `auth.py`). The access rule lives in one replaceable object (`Access`), so another method (a
  known Reticulum identity) can replace it later without touching the API.
- **Without a token** the core only answers requests addressed to a loopback host name (`127.0.0.1`, `localhost`, `[::1]`),
  which stops DNS-rebinding. A non-loopback bind **requires** a token (`--token` / `SAMVADA_TOKEN`).
- **Other web pages.** A request with an `Origin` that differs from the `Host` is refused (`cross_origin`), also with a valid
  token. So a page in the user's browser cannot use the local core. Non-GET requests with a body must be JSON (415 otherwise).
- **The token is a full-access secret**: whoever has it can read all messages, send as the user and publish files. Keep it
  out of Git and chats; the service script stores it in a file readable only by root (`samvada.env`, mode 600).
  The API speaks plain HTTP: on an untrusted network put it behind TLS (reverse proxy) or an SSH/VPN tunnel.

## Input that reaches the disk or the network
- **Names** of hosted pages and files are checked with `fullmatch` against a strict pattern (no `/`, no leading dot, no
  NUL, no newline, bounded length), so there is no path traversal; files are only ever opened inside the node folders.
  (Review result, 11.12.2026: the patterns used `match` with `$`, which accepted a trailing newline; fixed with `fullmatch`.)
- **Hashes** (32 hex characters) and **transfer ids** (`[A-Za-z0-9_-]{1,64}`) are validated the same way.
- **Sizes:** message text 100 000 characters, hosted page 200 kB, hosted file 500 kB (upload), downloads from other nodes
  10 MB. An upload without `content_base64` is refused (it used to create an empty file).
- Wrong JSON, wrong types and wrong content types give 4xx answers, not errors in the log or a crash (tested).
- **Pages from other nodes are untrusted.** The core only fetches and caches them; links and form fields stay data. A front
  end must not run anything from a page (Micron has no scripts); it must treat names and texts as text, not as markup.

## Limits (be honest)
- **Plugins run inside the core process** with the core's rights. They can read everything the core can. Today a plugin is
  as trusted as the core itself; install only plugins you trust. Soft permissions (declared, shown to the user) are
  planned; real isolation would need separate processes.
- **Reticulum itself:** anyone on the network can send LXMF messages and request hosted pages/files. The core does not
  filter senders yet; hosted content is public to everybody who knows the node's address.
- **No rate limiting** on the API (it is meant for one user). Do not expose it to the internet without a proxy that does.
- Packages and installers are not signed (see `install.md`).

## Reporting
Open an issue or write to the maintainer (ffuhrnew) before publishing details of a vulnerability.
