"""Keeps docs/openapi.json and the real routes in sync: a route without documentation (or the other way round) fails."""
import json
from pathlib import Path

from samvada.api import create_app

SPEC = json.loads((Path(__file__).resolve().parents[1] / "docs" / "openapi.json").read_text(encoding="utf-8"))
SKIP = {"/", "/assets"}   # the web UI files are not part of the API


def test_openapi_matches_routes(tmp_path):
    from conftest import build_app
    app = create_app(build_app(tmp_path))
    real = set()
    for r in app.router.routes():
        info = r.resource.get_info() if r.resource else {}
        path = info.get("formatter") or info.get("path")
        if not path or path in SKIP or path.startswith("/assets"):
            continue
        path = path.replace("{tail:.*}", "{tail}")
        methods = ["get", "post", "put", "patch", "delete"] if r.method == "*" else [r.method.lower()]
        if r.method == "HEAD":
            continue
        real |= {(path, m) for m in methods}
    documented = set()
    for path, ops in SPEC["paths"].items():
        for m in ops:
            if m in ("get", "post", "put", "patch", "delete"):
                documented.add((path, m))
    # a plugin-defined route answers every method; the spec lists it once (GET)
    real = {(p, m) for p, m in real if not (p.endswith("/api/{tail}") and m != "get")}
    assert real == documented, f"undocumented: {sorted(real - documented)}; stale: {sorted(documented - real)}"
