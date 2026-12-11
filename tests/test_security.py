"""Negative tests: hostile or broken input must be refused cleanly (4xx), never crash, never touch other files.

Why: the API is reachable from the network when the core listens on 0.0.0.0, and page/file names reach the disk.
How: throw path tricks, odd characters, huge and malformed bodies at the endpoints and check status codes and the disk.
"""
import pytest

from test_api import with_client

AUTH = {"Authorization": "Bearer s3cret"}
KW = dict(token="s3cret", host="127.0.0.1")

BAD_NAMES = ["..", "../x", "a/../b", ".hidden", "a\nb", "x\n", " lead", "a\x00b", "a" * 200, "a\\b", "", "%2e%2e"]


@pytest.mark.parametrize("name", BAD_NAMES)
def test_file_names_are_refused(tmp_path, name):
    from urllib.parse import quote

    async def t(c, core):
        url = "/api/v1/node/files/" + quote(name, safe="")
        r = await c.put(url, json={"content_base64": "aGk="}, headers=AUTH)
        assert r.status in (400, 404, 405), (name, r.status)
        assert (await c.delete(url, headers=AUTH)).status in (400, 404, 405)
        # nothing was written anywhere below tmp_path except the node's own folders
        assert not (tmp_path / "x").exists() and not (tmp_path.parent / "x").exists()
    with_client(tmp_path, t, **KW)


def test_file_upload_limits_and_garbage(tmp_path):
    import base64

    async def t(c, core):
        big = base64.b64encode(b"x" * 600_000).decode()
        assert (await c.put("/api/v1/node/files/big.bin", json={"content_base64": big}, headers=AUTH)).status in (400, 413)
        for body in ({"content_base64": "***not base64***"}, {"content_base64": 5}, {}, [], "x"):
            r = await c.put("/api/v1/node/files/a.bin", json=body, headers=AUTH)
            assert 400 <= r.status < 500, (body, r.status)
        r = await c.put("/api/v1/node/files/a.bin", data=b"{broken", headers={**AUTH, "Content-Type": "application/json"})
        assert 400 <= r.status < 500
        r = await c.put("/api/v1/node/files/a.bin", data=b"raw", headers={**AUTH, "Content-Type": "text/plain"})
        assert r.status == 415
    with_client(tmp_path, t, **KW)


def test_hashes_and_ids_are_validated(tmp_path):
    async def t(c, core):
        for bad in ("zz", "g" * 32, "a" * 31, "a" * 33, "../../etc"):
            assert (await c.get(f"/api/v1/conversations/{bad}/messages", headers=AUTH)).status in (400, 404)
            assert (await c.get(f"/api/v1/pages/{bad}?path=/page/index.mu", headers=AUTH)).status in (400, 404)
        for bad in ("a b", "x" * 65, "a/b", "\u00e9"):               # invalid transfer ids on a known-format node hash
            r = await c.get(f"/api/v1/pages/{'a' * 32}", params={"path": "/page/index.mu", "transfer": bad}, headers=AUTH)
            assert r.status in (400, 404), (bad, r.status)
        # a trailing newline must not slip through `$` (fullmatch is used everywhere)
        assert (await c.get("/api/v1/conversations/" + "c" * 32 + "%0A/messages", headers=AUTH)).status in (400, 404)
    with_client(tmp_path, t, **KW)


def test_message_content_limits(tmp_path):
    async def t(c, core):
        peer = "c" * 32
        for content in ("", "   ", "x" * 100_001, 5, None, ["a"]):
            r = await c.post(f"/api/v1/conversations/{peer}/messages", json={"content": content}, headers=AUTH)
            assert r.status == 400, (str(content)[:10], r.status)
    with_client(tmp_path, t, **KW)


def test_token_and_origin_checks(tmp_path):
    async def t(c, core):
        assert (await c.get("/api/v1/status")).status == 401
        assert (await c.get("/api/v1/status", headers={"Authorization": "Bearer s3cre"})).status in (401, 403)
        assert (await c.get("/api/v1/status", headers={"Authorization": "Bearer s3cret "})).status in (200, 401, 403)
        assert (await c.get("/api/v1/status", headers={"Authorization": "Basic czNjcmV0"})).status in (401, 403)
        # a page from another site must not be able to use the API, even with a valid token
        r = await c.get("/api/v1/status", headers={**AUTH, "Origin": "http://evil.example"})
        assert r.status == 403
        # the token in the query string is for WebSocket/links only; a wrong one is refused
        assert (await c.get("/api/v1/status?token=wrong")).status in (401, 403)
    with_client(tmp_path, t, **KW)
