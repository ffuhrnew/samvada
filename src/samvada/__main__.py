"""Command line entry point: `samvada` or `python -m samvada`. Only parses options and starts App."""
from __future__ import annotations
import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from . import __version__
from .app import App


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="samvada", description="samvada core (Reticulum/LXMF client daemon)")
    p.add_argument("--version", action="version", version=f"samvada {__version__}")
    p.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--storage-dir", default="./storage", help="identity, database and LXMF data")
    p.add_argument("--reticulum-config-dir", default=None, help="Reticulum config directory (default: ~/.reticulum)")
    p.add_argument("--plugin-dir", action="append", default=None, help="plugin folder, can be repeated (default: ./plugins)")
    p.add_argument("--token", default=os.environ.get("SAMVADA_TOKEN"),
                   help="access token, required for non-loopback binds (or env SAMVADA_TOKEN)")
    p.add_argument("--ui-dir", default=os.environ.get("SAMVADA_UI_DIR"),
                   help="serve a built web UI from this folder at / (or env SAMVADA_UI_DIR), e.g. samvada-web dist/")
    p.add_argument("--ready-line", action="store_true",
                   help="sidecar mode: print one JSON line {\"event\":\"ready\",\"host\",\"port\"} on stdout when listening "
                        "(use with --port 0 to let the OS pick a free port)")
    p.add_argument("--exit-on-stdin-eof", action="store_true",
                   help="sidecar mode: shut down when stdin is closed, i.e. when the parent process dies")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    # Reticulum prints its log to stdout. Under systemd/launchd stdout is a pipe and therefore block buffered, so
    # errors would only show up when the service stops. PYTHONUNBUFFERED has no effect on the packaged binary.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        app = App(Path(a.storage_dir), [Path(d) for d in (a.plugin_dir or ["plugins"])], a.host, a.port,
                  a.token, a.reticulum_config_dir, ui_dir=a.ui_dir,
                  ready_line=a.ready_line, exit_on_stdin_eof=a.exit_on_stdin_eof)
    except ValueError as exc:
        p.error(str(exc))
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
