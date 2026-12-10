"""Smoke test of a built core: start it like a desktop app would (sidecar mode) and talk to it.

Usage: python smoke.py <path to the samvada program>
Checks: the ready line, the token-protected API, loading and enabling a plugin, a clean stop when stdin closes.
"""
import json, shutil, subprocess, sys, tempfile, urllib.error, urllib.request
from pathlib import Path

exe = sys.argv[1]
work = Path(tempfile.mkdtemp(prefix="samvada-smoke-"))
(work / "reticulum").mkdir()
# The example plugin of this repo goes into the plugin folder: loading plugin code is the part that can break when frozen.
shutil.copytree(Path(__file__).resolve().parent.parent / "plugins" / "ping", work / "plugins" / "ping")
# A Reticulum config without interfaces keeps the test off every network.
(work / "reticulum" / "config").write_text("[reticulum]\n  enable_transport = False\n  share_instance = No\n\n[interfaces]\n")
token = "smoke-test-token"
env = {**__import__("os").environ, "SAMVADA_TOKEN": token}
p = subprocess.Popen([exe, "--port", "0", "--ready-line", "--exit-on-stdin-eof", "--storage-dir", str(work / "data"),
                      "--reticulum-config-dir", str(work / "reticulum"), "--plugin-dir", str(work / "plugins")],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
try:
    line = p.stdout.readline()
    info = json.loads(line)
    assert info["event"] == "ready", line
    base = f"http://127.0.0.1:{info['port']}/api/v1"

    def get(path, auth=True):
        req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token} if auth else {})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)

    status = get("/status")
    print("status ok:", {k: status[k] for k in list(status)[:4]})
    try:
        get("/status", auth=False)
        raise SystemExit("API answered without a token")
    except urllib.error.HTTPError as e:
        assert e.code == 401, e.code
    plugins = get("/plugins")
    names = [x["name"] for x in (plugins if isinstance(plugins, list) else plugins.get("plugins", []))]
    print("plugins:", names)
    assert "ping" in names, "example plugin not found"
    req = urllib.request.Request(base + "/plugins/ping/enable", method="POST", headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=20) as r:
        print("plugin enabled:", r.status)
    p.stdin.close()                       # the parent "dies": the core must stop by itself
    code = p.wait(timeout=180)   # right after the start the core computes its announce stamp (CPU busy); stopping can take a while
    print("exit code after stdin close:", code)
    assert code == 0, code
except BaseException:
    p.kill()
    print(p.stderr.read()[-3000:], file=sys.stderr)
    raise
print("SMOKE OK")
