"""One real node hosts a NomadNet page, another one fetches it over a local TCP link (about 10 s, no network)."""
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from test_e2e import spawn, wait_for

NODE = Path(__file__).with_name("e2e_pages.py")
pytestmark = pytest.mark.skipif(os.environ.get("SAMVADA_SKIP_E2E") == "1", reason="e2e disabled")


def spawn_pages(role, workdir, port):
    import json, queue, threading
    p = subprocess.Popen([sys.executable, str(NODE), role, str(workdir), str(port)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    q: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [q.put(json.loads(l)) for l in p.stdout if l.startswith("{")], daemon=True).start()
    return p, q


def test_browse_a_hosted_node(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    # The browser listens first, then the host connects: the host's automatic first announce is sent once,
    # right after its start, so the listener must already be there to hear it.
    browse, qb = spawn_pages("browse", tmp_path / "browse", port)
    try:
        wait_for(qb, "ready")
        host, qh = spawn_pages("host", tmp_path / "host", port)
        try:
            ready = wait_for(qh, "ready")
            assert ready["node"], "an enabled node must have an address right after start"
            seen = wait_for(qb, "node_seen")                      # the automatic first announce carried the node
            assert seen["name"] == "Hosted Node" and seen["dest"] == ready["node"]
            assert "Hello from the hosted node" in wait_for(qb, "page")["content"]
            assert "hosted by samvada" in wait_for(qb, "index")["content"]    # default index.mu was created
            missing = wait_for(qb, "missing")
            assert missing["ok"] is False and missing["error"] == "request_failed"
            f = wait_for(qb, "file")                                # a binary file, announced name included
            assert f["name"] == "note.txt" and bytes.fromhex(f["hex"]) == b"file content \x00\x01 binary ok"
            assert wait_for(qb, "done")
        finally:
            host.kill()
    finally:
        browse.kill()
