"""The Reticulum/LXMF side of the core: identity, delivery, announces, propagation.

RNS and LXMF call back from their own threads, so everything that reaches the event bus
is handed over to the asyncio loop with run_coroutine_threadsafe."""
from __future__ import annotations
import sys
import asyncio
import logging
import multiprocessing
import os
import time
from pathlib import Path
from typing import Any, Callable

import LXMF
import RNS

from .diagnostics import GRACE_SECONDS, log_interfaces
from .errors import UnknownDestination
from .events import EventBus
from .nomadnet import MAX_FILE_BYTES, Fetched, NodeHost, PageBrowser, form_data
from .pages import NodePages
from .store import Store

log = logging.getLogger("samvada.engine")

# Announce aspects the core itself always listens to (they feed the peers/nodes lists in the store).
# Plugins may watch more aspects; those are reference counted in Engine.watch_aspect.
CORE_ASPECTS = ("lxmf.delivery", "lxmf.propagation", "nomadnetwork.node")

# LXMF message states as plain strings: the API never exposes LXMF's integer constants,
# so front ends do not depend on the library version.
STATE_NAMES = {
    LXMF.LXMessage.GENERATING: "generating", LXMF.LXMessage.OUTBOUND: "outbound",
    LXMF.LXMessage.SENDING: "sending", LXMF.LXMessage.SENT: "sent",
    LXMF.LXMessage.DELIVERED: "delivered", LXMF.LXMessage.REJECTED: "rejected",
    LXMF.LXMessage.CANCELLED: "cancelled", LXMF.LXMessage.FAILED: "failed",
}
# Delivery methods by API name. opportunistic = single packet, direct = link to the peer,
# propagated = store-and-forward via a propagation node.
METHODS = {"opportunistic": LXMF.LXMessage.OPPORTUNISTIC, "direct": LXMF.LXMessage.DIRECT,
           "propagated": LXMF.LXMessage.PROPAGATED}
METHOD_NAMES = {v: k for k, v in METHODS.items()}


def load_or_create_identity(path: Path) -> RNS.Identity:
    """Load the core's identity from `path`, or create and save a new one (file mode 600: it holds the private key).
    The identity IS the user's address in the network, so this file must survive updates."""
    if path.exists():
        return RNS.Identity.from_file(str(path))
    identity = RNS.Identity()
    path.parent.mkdir(parents=True, exist_ok=True)
    identity.to_file(str(path))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return identity


class _AnnounceHandler:
    """Adapter that Reticulum wants: an object with `aspect_filter` and `received_announce`.
    It forwards every announce of one aspect to a single callback on the engine."""
    def __init__(self, aspect: str, callback: Callable[[str, bytes, Any, Any], None]) -> None:
        self.aspect_filter = aspect
        self.receive_path_responses = False
        self._callback = callback

    def received_announce(self, destination_hash, announced_identity, app_data):
        self._callback(self.aspect_filter, destination_hash, announced_identity, app_data)


def _hex(b: bytes | None) -> str | None:
    """Hashes travel as hex strings in the store and the API; None stays None."""
    return b.hex() if b is not None else None


class Engine:
    """Owns Reticulum, the LXMF router and the hosted NomadNet node.

    Public methods are called from the asyncio loop (API, plugins). Callbacks from RNS/LXMF arrive on foreign
    threads; they only touch the (thread-safe) store and hand events to the loop through `_emit`."""
    def __init__(self, store: Store, bus: EventBus, storage_path: Path,
                 reticulum_config_dir: str | None = None, pages: NodePages | None = None,
                 files: NodePages | None = None, log_to_stderr: bool = False) -> None:
        self.store, self.bus = store, bus
        # Reticulum prints its log lines to stdout by default. In sidecar mode stdout carries the JSON "ready" line that
        # the desktop app parses, so Reticulum's lines must go to stderr there (official `logdest` callback option).
        self.log_to_stderr = log_to_stderr
        self.storage_path = Path(storage_path)
        # The pages this core serves when its NomadNet node is enabled. The App shares the same object with the API.
        self.pages = pages or NodePages(self.storage_path / "pages")
        self.files = files or NodePages.for_files(self.storage_path / "files")   # downloadable files, same idea
        self.node: NodeHost | None = None            # created in start(), needs the identity
        self.browser = PageBrowser()                  # fetches pages from other people's nodes
        self.reticulum_config_dir = reticulum_config_dir
        self.loop: asyncio.AbstractEventLoop | None = None
        self.reticulum: RNS.Reticulum | None = None
        self.identity: RNS.Identity | None = None
        self.router: LXMF.LXMRouter | None = None
        self.local_destination = None
        self._handlers: dict[str, _AnnounceHandler] = {}
        self._watch_refs: dict[str, int] = {}
        self._announce_task: asyncio.Task | None = None
        self._report_timer: asyncio.TimerHandle | None = None   # one-off interface report
        self._last_announce = 0.0
        self._first_announce_done = False   # the automatic announce right after startup

    @staticmethod
    def _rns_log_to_stderr(line: str) -> None:
        """Log callback handed to Reticulum (see log_to_stderr)."""
        print(line, file=sys.stderr, flush=True)

    # -- lifecycle --------------------------------------------------------
    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.store.fail_unfinished_outbound()
        self.reticulum = RNS.Reticulum(self.reticulum_config_dir, logdest=self._rns_log_to_stderr
                                       if self.log_to_stderr else None)
        self.identity = load_or_create_identity(self.storage_path / "identity")
        self.router = LXMF.LXMRouter(identity=self.identity, storagepath=str(self.storage_path / "lxmf"))
        self.router.PROCESSING_INTERVAL = 1
        self.local_destination = self.router.register_delivery_identity(
            self.identity, display_name=self.display_name)
        self.router.register_delivery_callback(self._on_delivery)
        # The NomadNet node shares our identity but is a second destination with its own name (see node_name).
        self.node = NodeHost(self.identity, self.pages, self.files)
        if self.node_enabled:
            self.node.enable()
        node = self.store.get_setting("propagation_node")
        if node:
            self.router.set_outbound_propagation_node(bytes.fromhex(node))
        for aspect in CORE_ASPECTS:
            self.watch_aspect(aspect)
        self._announce_task = loop.create_task(self._announce_loop())
        log.info("LXMF address: %s", self.address)
        self._report_timer = loop.call_later(GRACE_SECONDS, self._report_interfaces)

    def _report_interfaces(self) -> None:
        """Log once which interfaces came up (see diagnostics.py)."""
        log_interfaces(RNS.Transport.interfaces, bool(self.reticulum.is_connected_to_shared_instance))

    def stop(self) -> None:
        """Shut down in the order Reticulum expects: LXMF router first (flushes its state), then Reticulum."""
        if self._announce_task:
            self._announce_task.cancel()
        if self._report_timer:
            self._report_timer.cancel()
        try:
            if self.router:
                self.router.exit_handler()
            RNS.Reticulum.exit_handler()
        except Exception:
            log.exception("error while shutting down Reticulum")
        self._stop_stamp_workers()

    @staticmethod
    def _stop_stamp_workers() -> None:
        """Reticulum computes announce stamps (proof-of-work) in worker processes. Python joins all such
        children at exit, so a stop during a stamp computation would wait until the stamp is done
        (seconds to minutes). The stamp is only cached once complete, so dropping it loses nothing:
        it is simply computed again at the next start."""
        children = multiprocessing.active_children()
        for child in children:
            child.terminate()
        for child in children:
            child.join(timeout=2)
            if child.is_alive():
                child.kill()
                child.join(timeout=1)
        if children:
            log.info("stopped %d stamp worker process(es)", len(children))

    # -- identity & settings ---------------------------------------------
    @property
    def address(self) -> str:
        return self.local_destination.hash.hex()

    @property
    def identity_hash(self) -> str:
        return self.identity.hash.hex()

    @property
    def announce_ready(self) -> bool:
        """RNS 1.6 stamps announces with proof-of-work. The first stamp of a new identity can take
        from seconds to minutes (longer on small boards); it is cached on disk afterwards."""
        if not RNS.Transport.STAMP_DESTINATIONS:
            return True
        return getattr(self.local_destination, "stamp", None) is not None

    @property
    def display_name(self) -> str:
        return self.store.get_setting("display_name", "Anonymous Peer")

    def set_display_name(self, name: str) -> None:
        self.store.set_setting("display_name", name)
        if self.local_destination is not None:
            self.local_destination.display_name = name

    # -- the hosted NomadNet node (second name) ----------------------------
    # A samvada core has TWO names: `display_name` is the person (LXMF address, shown in chats), `node_name` is the
    # NomadNet node that serves pages. They are announced separately and can be changed independently.
    @property
    def node_name(self) -> str:
        return self.store.get_setting("node_name", "Anonymous Node")

    def set_node_name(self, name: str) -> None:
        self.store.set_setting("node_name", name)     # takes effect with the next announce

    @property
    def node_enabled(self) -> bool:
        return bool(self.store.get_setting("node_enabled", False))

    @property
    def node_address(self) -> str | None:
        return self.node.address if self.node else None

    def set_node_enabled(self, enabled: bool) -> None:
        self.store.set_setting("node_enabled", enabled)
        if self.node is None:
            return
        if enabled:
            self.node.enable()
            self.node.announce(self.node_name)        # let the network know right away
        else:
            self.node.disable()

    def pages_changed(self) -> None:
        """The API calls this after the pages folder was edited, so the node serves the new set of pages."""
        if self.node:
            self.node.sync_handlers()

    def fetch_page(self, node_hash: str, path: str, fields: dict | None = None, variables: dict | None = None,
                   identify: bool = False, file: bool = False, on_progress=None, cancel=None) -> Fetched:
        """Fetch a page (or, with file=True, a file) of a remote node. Blocking: the API runs it in a worker thread.
        `on_progress(0..1)` and `cancel` (a threading.Event) are passed through for transfer progress and abort."""
        return self.browser.fetch(node_hash, path, form_data(fields, variables),
                                  identify_as=self.identity if identify else None,
                                  on_progress=on_progress, cancel=cancel,
                                  **({"max_bytes": MAX_FILE_BYTES} if file else {}))

    # -- announces --------------------------------------------------------
    def watch_aspect(self, aspect: str) -> None:
        """Listen for announces of an aspect. Reference counted, so plugins can share aspects."""
        self._watch_refs[aspect] = self._watch_refs.get(aspect, 0) + 1
        if aspect not in self._handlers:
            handler = _AnnounceHandler(aspect, self._on_announce)
            self._handlers[aspect] = handler
            RNS.Transport.register_announce_handler(handler)

    def unwatch_aspect(self, aspect: str) -> None:
        """Drop one reference; the handler is removed from Reticulum when the last user is gone.
        Core aspects are never removed, the core itself depends on them."""
        if aspect in CORE_ASPECTS:
            return
        self._watch_refs[aspect] = self._watch_refs.get(aspect, 1) - 1
        if self._watch_refs[aspect] <= 0 and aspect in self._handlers:
            RNS.Transport.deregister_announce_handler(self._handlers.pop(aspect))
            self._watch_refs.pop(aspect, None)

    def announce(self) -> None:
        """Announce ourselves: the LXMF address always, the NomadNet node too when it is enabled."""
        self.router.announce(self.local_destination.hash)
        if self.node_enabled and self.node:
            self.node.announce(self.node_name)
        self._last_announce = time.time()
        self._emit("announce.sent", {"address": self.address, "node": self.node_address})   # plugins may react

    async def _announce_loop(self) -> None:
        while True:
            # First announce, automatic. Reticulum 1.6 stamps every announce with a proof-of-work, and it only starts
            # computing that stamp when an announce is *requested* (so `announce_ready` stays false until then).
            # Requesting the first announce right at startup is therefore what starts the work; Reticulum queues it
            # and sends it by itself as soon as the stamp is ready, and `announce_ready` turns true at that moment.
            if not self._first_announce_done:
                try:
                    self.announce()
                    self._first_announce_done = True
                    log.info("first announce requested (it goes out when the stamp is ready)")
                except Exception:
                    log.exception("first announce failed")
            minutes = self.store.get_setting("announce_interval_minutes", 0)
            if minutes and time.time() - self._last_announce >= minutes * 60:
                try:
                    self.announce()
                except Exception:
                    log.exception("periodic announce failed")
            await asyncio.sleep(15)

    def _on_announce(self, aspect: str, destination_hash: bytes, identity: Any, app_data: Any) -> None:
        # Called on an RNS thread for every announce of a watched aspect. app_data differs per aspect, so decode
        # it here once; a malformed announce must never break the handler, hence the broad except.
        name = None
        try:
            if aspect == "lxmf.delivery":
                name = LXMF.display_name_from_app_data(app_data)
            elif aspect == "lxmf.propagation":
                name = LXMF.pn_name_from_app_data(app_data)
            elif app_data:
                name = app_data.decode("utf-8", "replace")
        except Exception:
            pass
        dest = destination_hash.hex()
        hops = RNS.Transport.hops_to(destination_hash)
        if aspect in CORE_ASPECTS:   # only core aspects are persisted; plugin aspects are just forwarded as events
            self.store.upsert_announce(dest, aspect, _hex(identity.hash) if identity else None, name, hops)
        self._emit("announce.received", {"aspect": aspect, "destination_hash": dest, "display_name": name,
                                         "hops": hops})

    # -- messaging --------------------------------------------------------
    def _on_delivery(self, lxm: LXMF.LXMessage) -> None:
        """Incoming message from LXMF: store it and tell the front ends. add_message returns False for a
        duplicate (same hash), which happens when a message arrives twice via different routes."""
        peer = lxm.source_hash.hex()
        msg = {
            "hash": lxm.hash.hex(), "peer": peer, "direction": "in", "source": peer,
            "destination": lxm.destination_hash.hex(), "title": lxm.title_as_string(),
            "content": lxm.content_as_string(), "state": "delivered",
            "method": METHOD_NAMES.get(lxm.method), "timestamp": lxm.timestamp or time.time(),
        }
        if self.store.add_message(msg):
            self._emit("lxmf.received", msg)

    def send(self, destination_hash: str, content: str, title: str = "", method: str = "direct") -> dict:
        """Queue a message. Needs the recipient's public key (from an earlier announce); without it we ask the
        network for a path and raise UnknownDestination so the caller can retry later. Delivery is asynchronous:
        state changes arrive through `_update_state` as `lxmf.state` events."""
        dest_bytes = bytes.fromhex(destination_hash)
        identity = RNS.Identity.recall(dest_bytes)
        if identity is None:
            RNS.Transport.request_path(dest_bytes)
            raise UnknownDestination(destination_hash)
        destination = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
        lxm = LXMF.LXMessage(destination, self.local_destination, content, title,
                             desired_method=METHODS[method])
        lxm.register_delivery_callback(self._on_state)
        lxm.register_failed_callback(self._on_failed)
        self.router.handle_outbound(lxm)
        msg = {
            "hash": lxm.hash.hex(), "peer": destination_hash, "direction": "out", "source": self.address,
            "destination": destination_hash, "title": title, "content": content,
            "state": STATE_NAMES.get(lxm.state, "outbound"), "method": method,
            "timestamp": lxm.timestamp or time.time(),
        }
        self.store.add_message(msg)
        self._emit("lxmf.state", {"hash": msg["hash"], "state": msg["state"], "peer": destination_hash})
        return msg

    def _on_state(self, lxm: LXMF.LXMessage) -> None:
        self._update_state(lxm)

    def _on_failed(self, lxm: LXMF.LXMessage) -> None:
        # Direct delivery gave up. If a propagation node is configured, hand the message to it so the recipient
        # gets it when they come online. The guard on desired_method prevents a loop for propagated failures.
        self._update_state(lxm)
        node = self.store.get_setting("propagation_node")
        if node and lxm.desired_method != LXMF.LXMessage.PROPAGATED and lxm.state == LXMF.LXMessage.FAILED:
            try:  # fall back to the propagation node, as NomadNet-style clients do
                self.send(lxm.destination_hash.hex(), lxm.content_as_string(), lxm.title_as_string(), "propagated")
            except Exception:
                log.exception("propagation fallback failed")

    def _update_state(self, lxm: LXMF.LXMessage) -> None:
        """Mirror an LXMF state change into the store and emit it only when the state really changed."""
        state = STATE_NAMES.get(lxm.state, "outbound")
        h = lxm.hash.hex()
        if self.store.set_message_state(h, state):
            self._emit("lxmf.state", {"hash": h, "state": state, "peer": lxm.destination_hash.hex()})

    # -- propagation ------------------------------------------------------
    def set_propagation_node(self, destination_hash: str | None) -> None:
        self.store.set_setting("propagation_node", destination_hash)
        if destination_hash:
            self.router.set_outbound_propagation_node(bytes.fromhex(destination_hash))
        else:
            self.router.outbound_propagation_node = None

    def sync_propagation(self) -> None:
        """Ask the propagation node for messages waiting for us; progress is visible in propagation_status()."""
        self.router.request_messages_from_propagation_node(self.identity)

    def propagation_status(self) -> dict:
        return {"node": self.store.get_setting("propagation_node"),
                "state": int(self.router.propagation_transfer_state),
                "progress": float(self.router.propagation_transfer_progress)}

    # -- Reticulum helpers for plugins ----------------------------------------
    def has_path(self, destination_hash: str) -> bool:
        return RNS.Transport.has_path(bytes.fromhex(destination_hash))

    def request_path(self, destination_hash: str) -> None:
        RNS.Transport.request_path(bytes.fromhex(destination_hash))

    def hops_to(self, destination_hash: str) -> int | None:
        """Hop count to a destination, or None when no path is known (Reticulum's sentinel PATHFINDER_M)."""
        h = RNS.Transport.hops_to(bytes.fromhex(destination_hash))
        return None if h == RNS.Transport.PATHFINDER_M else h

    # -- thread bridge --------------------------------------------------------
    def _emit(self, name: str, payload: dict) -> None:
        """Thread-safe bridge: schedule the async bus emit on the main loop from any thread."""
        if self.loop and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.bus.emit(name, payload), self.loop)
