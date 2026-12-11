"""A small in-memory cache for pages of remote NomadNet nodes.

What: remembers the text of recently fetched pages so opening them again costs no radio airtime.
Why:  every fetch opens a link and may cross several LoRa hops (seconds, sometimes minutes). Going back to a page or
      reopening an index is the common case in a browser, and pages rarely change within minutes.
How:  keyed by node, path and identify flag. Lifetime comes from the page itself when it carries NomadNet's cache
      directive on one of its first lines (`#!c=<seconds>`, 0 = never keep); otherwise a default of five minutes.
      Only plain page loads are cached, never form submissions. Bounded by entry count and total size; the least
      recently used entry goes first. Files are not cached (they are large and rarely reopened).
"""
from __future__ import annotations
import re
import time
from collections import OrderedDict
from typing import Callable

DEFAULT_TTL = 300.0            # seconds, when the page does not say
MAX_TTL = 24 * 3600.0          # no page may ask to be kept longer than a day
_DIRECTIVE = re.compile(rb"^#!c=(\d{1,9})\s*$")
Key = tuple[str, str, bool]


def page_ttl(body: bytes, default: float = DEFAULT_TTL) -> float:
    """Lifetime in seconds: the `#!c=N` header if present among the leading `#!` lines, else `default`."""
    for line in body.split(b"\n", 8)[:8]:
        line = line.strip()
        if not line.startswith(b"#!"):
            break                      # the header block ends at the first ordinary line
        m = _DIRECTIVE.match(line)
        if m:
            return min(float(m.group(1)), MAX_TTL)
    return default


class PageCache:
    """LRU cache with per-entry lifetime."""

    def __init__(self, default_ttl: float = DEFAULT_TTL, max_entries: int = 100, max_bytes: int = 5_000_000,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.default_ttl, self.max_entries, self.max_bytes, self._clock = default_ttl, max_entries, max_bytes, clock
        self._items: OrderedDict[Key, tuple[bytes, float, float]] = OrderedDict()   # key -> (body, stored_at, expires_at)
        self._size = 0

    @staticmethod
    def key(node: str, path: str, identify: bool) -> Key:
        return (node, path, bool(identify))

    def get(self, key: Key) -> tuple[bytes, float] | None:
        """Return (body, age in seconds) of a fresh entry, or None."""
        item = self._items.get(key)
        if item is None:
            return None
        body, stored, expires = item
        now = self._clock()
        if now >= expires:
            self._drop(key)
            return None
        self._items.move_to_end(key)           # recently used
        return body, now - stored

    def put(self, key: Key, body: bytes) -> bool:
        """Store a page. Returns False when it must not be kept (lifetime 0, or larger than the whole cache)."""
        ttl = page_ttl(body, self.default_ttl)
        if ttl <= 0 or len(body) > self.max_bytes:
            self._drop(key)
            return False
        self._drop(key)
        now = self._clock()
        self._items[key] = (body, now, now + ttl)
        self._size += len(body)
        while self._items and (len(self._items) > self.max_entries or self._size > self.max_bytes):
            self._drop(next(iter(self._items)))          # oldest first
        return True

    def clear(self) -> None:
        self._items.clear()
        self._size = 0

    def _drop(self, key: Key) -> None:
        item = self._items.pop(key, None)
        if item:
            self._size -= len(item[0])

    def __len__(self) -> int:
        return len(self._items)
