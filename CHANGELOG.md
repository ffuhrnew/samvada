# Changelog

## Unreleased

- Start-up log: one line per interface with a hint for device errors, warning when no interface is up.
- Reticulum's log lines appear immediately (stdout is line buffered).

## 0.1.0 (2026-12-11)

First release of the core.

- Reticulum/LXMF engine pinned to rns 1.6.2: identity, messaging, announces, propagation, hosted node (pages and files).
- Page browser with forms, identify and file download; in-memory page cache (header `#!c=<seconds>`, default 5 min,
  `refresh=1` bypasses it).
- Transfer progress (`transfer.progress` events) and abort (`DELETE /api/v1/transfers/{id}`). Note: progress and abort,
  not byte streaming; Reticulum delivers resources complete.
- HTTP/WebSocket API v1, frozen since 1.0.0, current minor 1.1.0 (additive changes only), documented in `docs/`.
- Plugin host and plugin API v1.
- Sidecar mode (`--port 0 --ready-line --exit-on-stdin-eof`) for desktop apps. In this mode Reticulum's log lines go to
  stderr, so stdout carries only the JSON ready line. A stop (stdin closed, SIGTERM) also ends Reticulum's
  stamp worker processes, so it no longer waits for a running announce stamp.
- `samvada --version`.
- Packages: `.deb` (amd64/arm64), Windows setup, macOS dmg; Linux/macOS service scripts.

### Known issues

- Installers are not code-signed: macOS and Windows warn on first start (see `docs/install.md`).
- On slow boards (e.g. Pi Zero 2 W) Reticulum 1.6.2 may log `Stamp generation IPC timeout, possible worker deadlock`; harmless, the stamp is found and cached (see `docs/install.md`).
- Slow serial RNodes can fail at start with `Radio state mismatch`; this comes from Reticulum 1.6.2 (see `docs/install.md`).
