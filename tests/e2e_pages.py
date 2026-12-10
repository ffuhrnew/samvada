"""Two real samvada nodes for the page test. Not a test itself.
usage: e2e_pages.py <host|browse> <workdir> <port>

host:   (connects to the browser) enables its NomadNet node, writes a page and then ONLY waits (it relies on the automatic first announce).
browse: (is the TCP server, starts first) waits for the node announce, fetches the page through the engine, prints it."""
import asyncio
import json
import os
import sys
from pathlib import Path

from samvada.engine import Engine
from samvada.events import EventBus
from samvada.store import Store

role, workdir, port = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])


def out(**kw):
    print(json.dumps(kw), flush=True)


async def main():
    rns = workdir / "rns"; rns.mkdir(parents=True, exist_ok=True)
    iface = (f"    type = TCPServerInterface\n    listen_ip = 127.0.0.1\n    listen_port = {port}\n"
             if role == "browse" else f"    type = TCPClientInterface\n    target_host = 127.0.0.1\n    target_port = {port}\n")
    (rns / "config").write_text(
        "[reticulum]\n  enable_transport = False\n  share_instance = No\n[logging]\n  loglevel = 2\n"
        "[stamps]\n  destination_cost = 6\n  destination_value = 6\n"
        f"[interfaces]\n  [[Link]]\n{iface}    enabled = yes\n    ingress_control = False\n")
    store, bus = Store(workdir / "samvada.db"), EventBus()
    engine = Engine(store, bus, workdir, str(rns))
    loop = asyncio.get_running_loop()
    seen = asyncio.Event()
    found = {}

    def on_announce(p):
        if p["aspect"] == "nomadnetwork.node":
            found.update(p); seen.set()

    bus.subscribe("announce.received", on_announce)
    if role == "host":
        engine.set_display_name("person-host")
        engine.set_node_name("Hosted Node")
        engine.set_node_enabled(True)                 # before start(): only stored, the node is created by start()
        engine.pages.write("hello.mu", ">Hello from the hosted node\n`!bold`!")
        engine.files.write_bytes("note.txt", b"file content \x00\x01 binary ok")
    engine.start(loop)
    out(event="ready", address=engine.address, node=engine.node_address)
    try:
        if role == "host":
            await asyncio.sleep(40)                   # the test kills us when it has what it needs
        else:
            await asyncio.wait_for(seen.wait(), 40)   # no explicit announce anywhere: the first one is automatic
            out(event="node_seen", name=found["display_name"], dest=found["destination_hash"])
            page = await loop.run_in_executor(None, engine.fetch_page, found["destination_hash"], "/page/hello.mu")
            out(event="page", content=page.body.decode())
            index = await loop.run_in_executor(None, engine.fetch_page, found["destination_hash"], "/page/index.mu")
            out(event="index", content=index.body.decode())
            try:
                await loop.run_in_executor(None, engine.fetch_page, found["destination_hash"], "/page/missing.mu")
                out(event="missing", ok=True)
            except Exception as exc:
                out(event="missing", ok=False, error=getattr(exc, "code", type(exc).__name__))
            got = await loop.run_in_executor(None, lambda: engine.fetch_page(found["destination_hash"], "/file/note.txt", file=True, identify=True))
            out(event="file", name=got.file_name, hex=got.body.hex())
            out(event="done")
    except Exception as exc:                          # show the reason instead of a silent timeout in the test
        out(event="error", error=repr(exc))
    finally:
        os._exit(0)

asyncio.run(main())
