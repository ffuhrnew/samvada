"""Who may talk to the core? This is the ONE place that decides, so it can be replaced.

Today the rule is an access token. Later a plugin or another build can supply a different `Access` object (for
example "only a known Reticulum identity", checked over a link) without touching the API code: the API only asks
`access.check(request, public)` and obeys the answer.
"""
from __future__ import annotations
import hmac
from typing import Protocol

from aiohttp import web

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]")


class Access(Protocol):
    def check(self, request: web.Request, public: bool) -> str | None:
        """Return None if the request may proceed, otherwise a stable error code ("unauthorized", "bad_host").
        `public` is true for requests that are allowed without credentials (the web UI's own files)."""


class TokenAccess:
    """Bearer token (`Authorization: Bearer <token>` or `?token=`). Without a token only loopback hosts are allowed."""

    def __init__(self, token: str | None, loopback_only: bool) -> None:
        self.token, self.loopback_only = token, loopback_only

    def check(self, request: web.Request, public: bool) -> str | None:
        if self.token and not public:
            supplied = request.headers.get("Authorization", "").removeprefix("Bearer ").strip() \
                or request.query.get("token", "")
            # compare_digest takes the same time for every input, so the token cannot be guessed byte by byte
            if not hmac.compare_digest(supplied.encode(), self.token.encode()):
                return "unauthorized"
        elif self.loopback_only and request.host.split(":")[0] not in LOOPBACK_HOSTS:
            # No token and bound to loopback: refuse requests addressed to any other host name.
            # This stops DNS-rebinding, where a web page tricks the browser into talking to 127.0.0.1.
            return "bad_host"
        return None
