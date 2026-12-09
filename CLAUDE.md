# samvada (core) – notes for Claude

- Answer the user in German; code, comments, commits in English (comments explain what / why / how). Type hints, tests.
- Plan, decisions and status: OpenCloud `/samvada/PLAN.md` (main copy). Read it first, update it at the end of a session.
- This repo is ONLY the core: Reticulum/LXMF engine, store, HTTP/WebSocket API, plugin host. Pinned to rns 1.6.2.
- Front ends live in their own repos and use only the API: ffuhrnew/samvada-tui, ffuhrnew/samvada-web.
  Never add UI code here. The core serves a built web UI only via `--ui-dir` / `SAMVADA_UI_DIR`.
- The API is the contract for all front ends and plugins: changes must be documented and versioned (API v1 work package).
- Test: `pip install -e ".[dev]" && pytest` (E2E with two real nodes; skip with `SAMVADA_SKIP_E2E=1`).
- Push to main only after the user's explicit go.
- Test containers (Debian 13 LXC): samvada-one 10.10.10.122 (core work), two .213, three .156, four .149, port 8000.
  Layout /opt/samvada/{app,data,reticulum,ui}; code owned by root, only data by service user `samvada`;
  update procedure is in PLAN.md. Give the user shell blocks as `bash -ex <<'EOF' … EOF`, never `set -e` in the login shell.
