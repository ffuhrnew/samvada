"""NomadNet compatibility: host a node (serve pages) and browse nodes of others.

A NomadNet node is a Reticulum destination with the aspects ("nomadnetwork", "node"). Visitors open a *link* to it and
send *requests*; the path of a request names what they want, e.g. "/page/index.mu". The answer is the Micron text of
that page. Everything here runs in Reticulum's own threads, so nothing in this file may touch asyncio objects directly.
"""
from __future__ import annotations
import logging
import threading
import time
from typing import Any, Callable

import RNS

from .errors import BrowseError, UnknownDestination
from .pages import NodePages

log = logging.getLogger("samvada.nomadnet")

PAGE_PREFIX = "/page/"            # NomadNet convention: pages are requested as /page/<file>
LINK_WAIT = 20.0                  # seconds to wait for a link to become active
PATH_WAIT = 15.0                  # seconds to wait for a route to a node we have not talked to yet
RESPONSE_WAIT = 30.0              # seconds to wait for the answer to a request


class NodeHost:
    """Makes this core visible as a NomadNet node and answers page requests from the `NodePages` folder."""

    def __init__(self, identity: RNS.Identity, pages: NodePages) -> None:
        self.identity, self.pages = identity, pages
        self.destination: RNS.Destination | None = None     # exists only while the node is enabled
        self._registered: set[str] = set()                   # request paths we have registered handlers for

    @property
    def address(self) -> str | None:
        return self.destination.hash.hex() if self.destination else None

    def enable(self) -> None:
        """Create the node destination (once) and register one request handler per page."""
        if self.destination is None:
            # IN + SINGLE: we receive links/requests; the hash comes from our identity, so it is stable across restarts.
            self.destination = RNS.Destination(self.identity, RNS.Destination.IN, RNS.Destination.SINGLE,
                                               "nomadnetwork", "node")
            # Accept links from anyone: a NomadNet node is public by design.
            self.destination.set_link_established_callback(lambda link: None)
        self.pages.ensure_index()
        self.sync_handlers()

    def disable(self) -> None:
        """Stop serving: remove handlers and forget the destination so the node can no longer be reached."""
        if self.destination is None:
            return
        for path in list(self._registered):
            self.destination.deregister_request_handler(path)
        self._registered.clear()
        RNS.Transport.deregister_destination(self.destination)
        self.destination = None

    def sync_handlers(self) -> None:
        """Make the registered request paths match the files in the pages folder (call after every edit)."""
        if self.destination is None:
            return
        wanted = {PAGE_PREFIX + name for name in self.pages.names()}
        for path in self._registered - wanted:
            self.destination.deregister_request_handler(path)
        for path in wanted - self._registered:
            self.destination.register_request_handler(
                path, response_generator=self._serve, allow=RNS.Destination.ALLOW_ALL)
        self._registered = wanted

    def _serve(self, path: str, data: Any, request_id: bytes, link_id: bytes,
               remote_identity: Any, requested_at: float) -> bytes | None:
        """Called by Reticulum for every page request. The returned bytes are sent back to the visitor."""
        name = path[len(PAGE_PREFIX):]
        try:
            return self.pages.read(name)          # re-read each time, so edits show up at once
        except (FileNotFoundError, ValueError):
            return None                            # no answer -> the visitor's request fails cleanly

    def announce(self, name: str) -> None:
        """Tell the network that this node exists. The node name travels as the announce's app data."""
        if self.destination is not None:
            self.destination.announce(app_data=name.encode("utf-8"))


class PageBrowser:
    """Fetches pages from nodes of other people (the client side of NomadNet)."""

    def fetch(self, node_hash: str, path: str, data: dict[str, str] | None = None,
              path_wait: float = PATH_WAIT, link_wait: float = LINK_WAIT,
              response_wait: float = RESPONSE_WAIT) -> bytes:
        """Open a link to the node, send one request, return the raw answer. Blocks, so call it from a worker thread.

        Raises UnknownDestination (no announce seen), BrowseError("no_path" | "no_link" | "request_failed" |
        "bad_response").
        """
        node = bytes.fromhex(node_hash)
        identity = RNS.Identity.recall(node)
        if identity is None:
            RNS.Transport.request_path(node)       # ask the network; an announce may arrive shortly
            raise UnknownDestination(node_hash)
        destination = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "nomadnetwork", "node")

        # 1. a route to the node
        if not RNS.Transport.has_path(node):
            RNS.Transport.request_path(node)
            if not _wait(lambda: RNS.Transport.has_path(node), path_wait):
                raise BrowseError("no_path", "No route to the node (yet). It may be out of reach.")

        # 2. an encrypted link
        link = RNS.Link(destination)
        try:
            if not _wait(lambda: link.status == RNS.Link.ACTIVE, link_wait):
                raise BrowseError("no_link", "The node did not accept a link in time.")

            # 3. one request, answered by callback from Reticulum's thread; we wait on an Event
            done, result = threading.Event(), {}

            def on_response(receipt: Any) -> None:
                result["data"] = receipt.response
                done.set()

            def on_failed(receipt: Any) -> None:
                result["failed"] = True
                done.set()

            link.request(path, data=data, response_callback=on_response, failed_callback=on_failed,
                         timeout=response_wait)
            if not done.wait(response_wait + 5) or result.get("failed"):
                raise BrowseError("request_failed", "The node did not answer the request.")
            body = result.get("data")
            if not isinstance(body, (bytes, bytearray)):
                # Files and dynamic answers have other shapes; this core only browses pages for now.
                raise BrowseError("bad_response", "The node answered with something that is not a page.")
            return bytes(body)
        finally:
            link.teardown()                         # one request per link keeps radio airtime and state small


def form_data(fields: dict[str, str] | None, variables: dict[str, str] | None) -> dict[str, str] | None:
    """Build the request data NomadNet nodes expect: form fields as `field_<name>`, link variables as `var_<name>`."""
    out: dict[str, str] = {}
    for k, v in (fields or {}).items():
        out[f"field_{k}"] = str(v)
    for k, v in (variables or {}).items():
        out[f"var_{k}"] = str(v)
    return out or None


def _wait(condition: Callable[[], bool], seconds: float, step: float = 0.2) -> bool:
    """Poll `condition` until it is true or the time is up."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(step)
    return condition()
