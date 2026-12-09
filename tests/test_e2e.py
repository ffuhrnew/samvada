"""Two real nodes talk LXMF over a local TCP link (needs no network, takes ~10 s)."""
import json
import os
import queue
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

NODE = Path(__file__).with_name("e2e_node.py")
pytestmark = pytest.mark.skipif(os.environ.get("SAMVADA_SKIP_E2E") == "1", reason="e2e disabled")


def spawn(role, workdir, port):
    p = subprocess.Popen([sys.executable, str(NODE), role, str(workdir), str(port)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    q: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [q.put(json.loads(l)) for l in p.stdout if l.startswith("{")], daemon=True).start()
    return p, q


def wait_for(q, event, timeout=60):
    seen = []
    while True:
        try:
            msg = q.get(timeout=timeout)
        except queue.Empty:
            pytest.fail(f"timeout waiting for {event!r}, saw {seen}")
        seen.append(msg)
        if msg["event"] == event:
            return msg


def test_two_nodes_exchange_a_message(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    a, qa = spawn("a", tmp_path / "a", port)
    try:
        ready_a = wait_for(qa, "ready")
        b, qb = spawn("b", tmp_path / "b", port)
        try:
            wait_for(qb, "ready")
            seen = wait_for(qb, "seen")
            assert seen["addr"] == ready_a["address"] and seen["name"] == "node-a"  # announce with display name
            got = wait_for(qa, "received")
            assert got["content"] == "hello from b"
            assert wait_for(qb, "done")
        finally:
            b.kill()
    finally:
        a.kill()
