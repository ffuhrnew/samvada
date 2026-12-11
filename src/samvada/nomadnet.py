"""NomadNet compatibility: host a node (serve pages) and browse nodes of others.

A NomadNet node is a Reticulum destination with the aspects ("nomadnetwork", "node"). Visitors open a *link* to it and
send *requests*; the path of a request names what they want, e.g. "/page/index.mu". The answer is the Micron text of
that page. Everything here runs in Reticulum's own threads, so nothing in this file may touch asyncio objects directly.
"""
from __future__ import annotations
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import RNS

from .errors import BrowseError, UnknownDestination
from .pages import NodePages

log = logging.getLogger("samvada.nomadnet")

PAGE_PREFIX = "/page/"            # NomadNet convention: pages are requested as /page/<file>
FILE_PREFIX = "/file/"            # ... and downloadable files as /file/<name>
LINK_WAIT = 20.0                  # seconds to wait for a link to become active
PATH_WAIT = 15.0                  # seconds to wait for a route to a node we have not talked to yet
RESPONSE_WAIT = 30.0              # seconds to wait for the answer to a request
MAX_PAGE_BYTES = 500_000          # a page answer larger than this is refused (pages are text, and travel over radio)
MAX_FILE_BYTES = 10_000_000       # the largest file this core downloads into memory in one go


@dataclass
class Fetched:
    """What a node answered: the bytes, and for files the name the node announced for it."""
    body: bytes
    file_name: str | None = None          # set when the node sent a file (a Reticulum resource with metadata)

    @property
    def is_file(self) -> bool:
        return self.file_name is not None


class NodeHost:
    """Makes this core visible as a NomadNet node and answers page requests from the `NodePages` folder."""

    def __init__(self, identity: RNS.Identity, pages: NodePages, files: NodePages | None = None) -> None:
        self.identity, self.pages, self.files = identity, pages, files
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
        if self.files is not None:
            wanted |= {FILE_PREFIX + name for name in self.files.names()}
        for path in self._registered - wanted:
            self.destination.deregister_request_handler(path)
        for path in wanted - self._registered:
            self.destination.register_request_handler(
                path, response_generator=self._serve, allow=RNS.Destination.ALLOW_ALL)
        self._registered = wanted

    def _serve(self, path: str, data: Any, request_id: bytes, link_id: bytes,
               remote_identity: Any, requested_at: float) -> Any:
        """Called by Reticulum for every page request. The returned bytes are sent back to the visitor."""
        try:
            if path.startswith(FILE_PREFIX) and self.files is not None:
                name = path[len(FILE_PREFIX):]
                # A file answer is [open file, metadata]: Reticulum sends it as a resource (it needs a real file
                # handle for that) and the visitor receives the name from the metadata.
                return [self.files.open_binary(name), {"name": name.encode("utf-8")}]
            return self.pages.read(path[len(PAGE_PREFIX):])   # re-read each time, so edits show up at once
        except (FileNotFoundError, ValueError):
            return None                            # no answer -> the visitor's request fails cleanly

    def announce(self, name: str) -> None:
        """Tell the network that this node exists. The node name travels as the announce's app data."""
        if self.destination is not None:
            self.destination.announce(app_data=name.encode("utf-8"))


class PageBrowser:
    """Fetches pages from nodes of other people (the client side of NomadNet)."""

    def fetch(self, node_hash: str, path: str, data: dict[str, str] | None = None,
              identify_as: RNS.Identity | None = None, max_bytes: int = MAX_PAGE_BYTES,
              path_wait: float = PATH_WAIT, link_wait: float = LINK_WAIT,
              response_wait: float = RESPONSE_WAIT, on_progress: Callable[[float], None] | None = None,
              cancel: threading.Event | None = None) -> Fetched:
        """Open a link to the node, send one request, return the answer. Blocks, so call it from a worker thread.

        `identify_as`: tell the node who we are (some nodes only show certain pages to known identities).
        `max_bytes`: refuse answers larger than this (Reticulum rejects them while they arrive).

        `on_progress(0..1)`: called from a Reticulum thread while a big answer arrives.
        `cancel`: set this event (from any thread) to abandon the fetch; it then raises BrowseError("cancelled").

        Raises UnknownDestination (no announce seen), BrowseError("no_path" | "no_link" | "request_failed" |
        "bad_response" | "cancelled").
        """
        def cancelled() -> bool:
            return cancel is not None and cancel.is_set()

        def check_cancel() -> None:
            if cancelled():
                raise BrowseError("cancelled", "The transfer was cancelled.")

        node = bytes.fromhex(node_hash)
        identity = RNS.Identity.recall(node)
        if identity is None:
            RNS.Transport.request_path(node)       # ask the network; an announce may arrive shortly
            raise UnknownDestination(node_hash)
        destination = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "nomadnetwork", "node")

        # 1. a route to the node
        if not RNS.Transport.has_path(node):
            RNS.Transport.request_path(node)
            if not _wait(lambda: RNS.Transport.has_path(node) or cancelled(), path_wait):
                check_cancel()
                raise BrowseError("no_path", "No route to the node (yet). It may be out of reach.")

        # 2. an encrypted link
        link = RNS.Link(destination)
        try:
            if not _wait(lambda: link.status == RNS.Link.ACTIVE or cancelled(), link_wait):
                check_cancel()
                raise BrowseError("no_link", "The node did not accept a link in time.")

            check_cancel()
            if identify_as is not None:
                link.identify(identify_as)         # optional; the node learns our identity over the encrypted link

            # 3. one request, answered by callback from Reticulum's thread; we wait on an Event
            done, result = threading.Event(), {}

            def on_response(receipt: Any) -> None:
                # Read a file answer HERE: Reticulum closes the file handle as soon as this callback returns.
                try:
                    result["fetched"] = _to_fetched(receipt.response, getattr(receipt, "metadata", None))
                except BrowseError as exc:
                    result["error"] = exc
                done.set()

            def on_failed(receipt: Any) -> None:
                result["failed"] = True
                done.set()

            def progress(receipt: Any) -> None:
                if on_progress is not None:
                    try:
                        on_progress(float(receipt.progress))
                    except Exception:           # a broken listener must not disturb the transfer
                        pass

            link.request(path, data=data, response_callback=on_response, failed_callback=on_failed,
                         progress_callback=progress, timeout=response_wait, max_response_size=max_bytes)
            # Big answers arrive as a Reticulum resource (transfer time grows with size), so give them more time.
            # Wait in short steps so a cancel request is noticed quickly.
            limit = time.monotonic() + response_wait + 5 + (min(300.0, max_bytes / 20_000) if max_bytes > MAX_PAGE_BYTES else 0)
            while not done.is_set() and time.monotonic() < limit and not cancelled():
                done.wait(0.2)
            check_cancel()
            if not done.is_set() or result.get("failed"):
                raise BrowseError("request_failed", "The node did not answer, or the answer was too large.")
            if "error" in result:
                raise result["error"]
            return result["fetched"]
        finally:
            link.teardown()                         # one request per link keeps radio airtime and state small


def _to_fetched(data: Any, metadata: Any) -> Fetched:
    """Turn what Reticulum delivers into bytes. A page is plain bytes; a file is a file object plus a metadata dict."""
    name = None
    if isinstance(metadata, dict) and metadata.get("name"):
        raw = metadata["name"]
        name = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    if hasattr(data, "read"):
        handle = data
        try:
            data = handle.read()
        finally:
            handle.close()
    if not isinstance(data, (bytes, bytearray)):
        raise BrowseError("bad_response", "The node answered with something that is neither a page nor a file.")
    return Fetched(bytes(data), name)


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
