"""Sidecar mode: a parent process starts the core with --port 0 and learns the port from one stdout line.
Uses the real core with a private Reticulum config (no interfaces), about 5 s."""
import json
import os
import subprocess
import sys
import urllib.request

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("SAMVADA_SKIP_E2E") == "1", reason="e2e disabled")


def test_sidecar_ready_line_and_exit_on_stdin_close(tmp_path):
    rns = tmp_path / "rns"
    rns.mkdir()
    (rns / "config").write_text("[reticulum]\n  enable_transport = False\n  share_instance = No\n\n[interfaces]\n")
    env = {**os.environ, "SAMVADA_TOKEN": "sidecar-test-token"}
    p = subprocess.Popen([sys.executable, "-m", "samvada", "--port", "0", "--ready-line", "--exit-on-stdin-eof",
                          "--storage-dir", str(tmp_path / "data"), "--reticulum-config-dir", str(rns),
                          "--plugin-dir", str(tmp_path / "none")],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
    try:
        ready = json.loads(p.stdout.readline())             # the first and only stdout line
        assert ready["event"] == "ready" and ready["port"] > 0
        req = urllib.request.Request(f"http://127.0.0.1:{ready['port']}/api/v1/status",
                                     headers={"Authorization": "Bearer sidecar-test-token"})
        with urllib.request.urlopen(req, timeout=10) as r:
            assert "address" in json.load(r)
        p.stdin.close()                                      # parent "dies": the core must follow
        assert p.wait(timeout=20) == 0
    finally:
        if p.poll() is None:
            p.kill()


def test_version_flag_prints_the_version():
    """`samvada --version` is what the install docs and the app's test checklist tell users to run."""
    import subprocess, sys
    from samvada import __version__
    out = subprocess.run([sys.executable, "-m", "samvada", "--version"], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == f"samvada {__version__}"


def test_sidecar_sends_reticulum_log_lines_to_stderr(tmp_path, monkeypatch):
    """stdout carries the JSON ready line in sidecar mode, so Reticulum must not print its log there."""
    import pytest
    from samvada import engine as eng
    from samvada.events import EventBus
    from samvada.store import Store

    seen = {}

    class Stop(Exception):
        pass

    def fake_reticulum(config_dir, **kw):
        seen.update(kw)
        raise Stop

    monkeypatch.setattr(eng.RNS, "Reticulum", fake_reticulum)
    for sidecar in (True, False):
        seen.clear()
        e = eng.Engine(Store(tmp_path / f"s{sidecar}.db"), EventBus(), tmp_path / f"d{sidecar}", None, log_to_stderr=sidecar)
        with pytest.raises(Stop):
            e.start(None)
        assert callable(seen["logdest"]) if sidecar else seen["logdest"] is None
