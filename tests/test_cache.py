"""Page cache (unit) and its use by the API: cached reads, refresh, forms never cached, progress and cancel."""
import asyncio
import threading

from aiohttp.test_utils import TestClient, TestServer

from conftest import build_app, run
from samvada.api import create_app
from samvada.cache import DEFAULT_TTL, PageCache, page_ttl

NODE = "e" * 32


def test_page_ttl_reads_the_directive_in_the_header_block_only():
    assert page_ttl(b"#!c=3600\n>Title") == 3600
    assert page_ttl(b"#!fg=ddd\n#!c=60\n>Title") == 60
    assert page_ttl(b"#!c=0\n>x") == 0
    assert page_ttl(b">Title\n#!c=60") == DEFAULT_TTL        # not in the header block
    assert page_ttl(b"#!c=999999999\n") == 24 * 3600            # capped at a day
    assert page_ttl(b"plain") == DEFAULT_TTL


def test_cache_expiry_limits_and_lru():
    now = [100.0]
    cache = PageCache(default_ttl=10, max_entries=2, max_bytes=100, clock=lambda: now[0])
    k = lambda n: cache.key(n, "/page/index.mu", False)
    cache.put(k("a"), b"one"); now[0] += 4
    assert cache.get(k("a")) == (b"one", 4.0)
    cache.put(k("b"), b"two"); cache.put(k("c"), b"three")        # third entry pushes out the least recently used
    assert cache.get(k("b")) is None or cache.get(k("a")) is None
    now[0] += 11
    assert cache.get(k("c")) is None                              # expired
    assert cache.put(k("z"), b"#!c=0\nnever") is False            # the page asks not to be kept
    assert cache.put(k("big"), b"x" * 101) is False               # larger than the whole cache
    assert len(cache) == 0 or all(cache.get(x) is None for x in [k("a"), k("b"), k("c")])


def test_api_caches_pages_and_refresh_bypasses(tmp_path):
    async def go():
        core = build_app(tmp_path)
        core.engine.remote_pages[(NODE, "/page/index.mu")] = b">Hello"
        async with TestClient(TestServer(create_app(core))) as c:
            r1 = await (await c.get(f"/api/v1/pages/{NODE}")).json()
            r2 = await (await c.get(f"/api/v1/pages/{NODE}")).json()
            assert (r1["cached"], r2["cached"]) == (False, True) and core.engine.fetch_count == 1
            assert (await (await c.get(f"/api/v1/pages/{NODE}?refresh=1")).json())["cached"] is False
            assert core.engine.fetch_count == 2
            await c.get(f"/api/v1/pages/{NODE}?identify=1")                    # another key: identify differs
            assert core.engine.fetch_count == 3
            # a form submission is never answered from the cache and never stored
            await c.post(f"/api/v1/pages/{NODE}", json={"path": "/page/index.mu", "fields": {"a": "1"}})
            await c.post(f"/api/v1/pages/{NODE}", json={"path": "/page/index.mu", "fields": {"a": "1"}})
            assert core.engine.fetch_count == 5
            # a page that forbids caching is fetched every time
            core.engine.remote_pages[(NODE, "/page/live.mu")] = b"#!c=0\n>Live"
            await c.get(f"/api/v1/pages/{NODE}?path=/page/live.mu"); await c.get(f"/api/v1/pages/{NODE}?path=/page/live.mu")
            assert core.engine.fetch_count == 7
    run(go())


def test_progress_events_and_bad_transfer_ids(tmp_path):
    async def go():
        core = build_app(tmp_path)
        core.engine.remote_pages[(NODE, "/file/a.bin")] = __import__("samvada.nomadnet", fromlist=["Fetched"]).Fetched(b"x", "a.bin")
        seen = []
        core.bus.subscribe("transfer.progress", lambda p: seen.append(p))
        async with TestClient(TestServer(create_app(core))) as c:
            r = await c.get(f"/api/v1/files/{NODE}?path=/file/a.bin&transfer=t1")
            assert r.status == 200
            await asyncio.sleep(0.1)                                         # events hop threads, let them arrive
            assert [p["progress"] for p in seen] == [0.5, 1.0] and seen[0]["transfer"] == "t1"
            assert (await c.get(f"/api/v1/files/{NODE}?path=/file/a.bin&transfer=bad id!")).status == 400
            assert core.transfers == {}                                        # nothing left behind
    run(go())


def test_cancel_a_running_transfer(tmp_path):
    async def go():
        core = build_app(tmp_path)
        started = threading.Event()

        def slow_fetch(node, path, fields=None, variables=None, identify=False, file=False, on_progress=None, cancel=None):
            from samvada.errors import BrowseError
            started.set()
            if cancel.wait(5):
                raise BrowseError("cancelled", "The transfer was cancelled.")
            raise BrowseError("request_failed", "timeout")

        core.engine.fetch_page = slow_fetch
        async with TestClient(TestServer(create_app(core))) as c:
            task = asyncio.ensure_future(c.get(f"/api/v1/files/{NODE}?path=/file/big.bin&transfer=t9"))
            await asyncio.get_running_loop().run_in_executor(None, started.wait, 5)
            assert (await c.delete("/api/v1/transfers/t9")).status == 200
            r = await task
            assert r.status == 409 and (await r.json())["error"] == "cancelled"
            assert (await c.delete("/api/v1/transfers/t9")).status == 404      # gone
    run(go())
