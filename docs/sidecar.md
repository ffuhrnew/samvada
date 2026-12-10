# Running the core as a sidecar (for desktop apps)

A desktop app can bundle the core and start it as a child process. The core then belongs to the app: it listens only
on loopback, uses a random free port and a random token, and stops when the app ends.

    SAMVADA_TOKEN=<random> samvada --port 0 --ready-line --exit-on-stdin-eof \
        --storage-dir <app data>/core --reticulum-config-dir <app data>/reticulum --plugin-dir <app data>/plugins

- `--port 0`: the OS picks a free port.
- `--ready-line`: when the API is listening, the core prints exactly one JSON line on **stdout**:
  `{"event": "ready", "host": "127.0.0.1", "port": 53124}`. Logs go to **stderr**, so stdout stays clean.
  Read that one line, then talk to `http://host:port/api/v1` with `Authorization: Bearer <token>`.
- `--exit-on-stdin-eof`: start the child with a piped stdin and keep it open. When the app quits or crashes the pipe
  closes and the core shuts down cleanly (no orphan process). Normal stop: SIGTERM, or close stdin.
- Pass the token through the environment (`SAMVADA_TOKEN`), not on the command line, where other users could see it.
- Use a separate `--storage-dir` per app so the app never touches another core's identity.
