"""One real samvada node (RNS + LXMF) for the end-to-end test. Not a test itself.
usage: e2e_node.py <a|b> <workdir> <port>"""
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
             if role == "a" else f"    type = TCPClientInterface\n    target_host = 127.0.0.1\n    target_port = {port}\n")
    (rns / "config").write_text(
        f"[reticulum]\n  enable_transport = False\n  share_instance = No\n[logging]\n  loglevel = {os.environ.get('E2E_LOGLEVEL', '2')}\n"
        # RNS 1.6 stamps announces with proof-of-work (default target value 25, minutes on a slow CPU the
        # first time). Tests use a low value so they stay fast; real nodes keep the default.
        "[stamps]\n  destination_cost = 6\n  destination_value = 6\n"
        f"[interfaces]\n  [[Link]]\n{iface}    enabled = yes\n    ingress_control = False\n")
    store, bus = Store(workdir / "samvada.db"), EventBus()
    engine = Engine(store, bus, workdir, str(rns))
    loop = asyncio.get_running_loop()
    got_announce, got_msg, got_state = asyncio.Event(), asyncio.Event(), asyncio.Event()
    peer = {}

    def on_announce(p):
        out(event="announce", aspect=p["aspect"], dest=p["destination_hash"][:8])
        if p["aspect"] == "lxmf.delivery" and p["destination_hash"] != engine.address:
            peer["addr"] = p["destination_hash"]; got_announce.set()

    def on_msg(p): out(event="received", content=p["content"], peer=p["peer"]); got_msg.set()

    def on_state(p):
        out(event="state", state=p["state"])
        if p["state"] == "delivered":
            got_state.set()

    bus.subscribe("announce.received", on_announce)
    bus.subscribe("lxmf.received", on_msg)
    bus.subscribe("lxmf.state", on_state)
    engine.set_display_name("node-" + role)
    engine.start(loop)
    out(event="ready", address=engine.address)
    try:
        if role == "a":
            for _ in range(30):
                engine.announce()
                try:
                    await asyncio.wait_for(got_msg.wait(), 2)
                    break
                except asyncio.TimeoutError:
                    pass
            await asyncio.sleep(3)
        else:
            for _ in range(30):
                engine.announce()
                try:
                    await asyncio.wait_for(got_announce.wait(), 2)
                    break
                except asyncio.TimeoutError:
                    pass
            row = store.announces(aspect="lxmf.delivery")
            out(event="seen", name=row[0]["display_name"] if row else None, addr=peer.get("addr"))
            engine.send(peer["addr"], "hello from b", "greeting")
            await asyncio.wait_for(got_state.wait(), 40)
            out(event="done")
    finally:
        os._exit(0)

asyncio.run(main())
