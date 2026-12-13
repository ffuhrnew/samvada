"""Start-up report about Reticulum's interfaces.

what: one log line per interface (up / FAILED), a hint for the usual device errors, a warning when nothing is up.
why:  Reticulum keeps running without any working interface and the core then looks healthy.
how:  only reads attributes of the objects in RNS.Transport.interfaces and checks the device file. It never changes
      anything in Reticulum."""
from __future__ import annotations
import logging
import os
import stat
from typing import Any, Iterable

log = logging.getLogger("samvada.interfaces")

# Reticulum needs a moment: TCP connects and RNode setup finish in background threads.
GRACE_SECONDS = 15.0


def _names(uid: int, gid: int) -> tuple[str, str]:
    """User and group name for numeric ids; the number itself when the system has no entry."""
    import grp
    import pwd
    try:
        user = pwd.getpwuid(uid).pw_name
    except KeyError:
        user = str(uid)
    try:
        group = grp.getgrgid(gid).gr_name
    except KeyError:
        group = str(gid)
    return user, group


def device_hint(path: str) -> str | None:
    """Why the device at `path` cannot be used by this process, or None when the file itself looks fine."""
    if os.name != "posix" or not path.startswith("/"):
        return None
    try:
        info = os.stat(path)          # follows symlinks such as /dev/RNode
    except FileNotFoundError:
        return f"device {path} not found: check the USB cable and the udev rule"
    except OSError as exc:
        return f"device {path} cannot be checked: {exc}"
    if os.access(path, os.R_OK | os.W_OK):
        return None
    owner, group = _names(info.st_uid, info.st_gid)
    user, _ = _names(os.geteuid(), os.getegid())
    mine = sorted({_names(os.geteuid(), g)[1] for g in [os.getegid(), *os.getgroups()]})
    real = os.path.realpath(path)
    where = path if real == path else f"{path} -> {real}"
    return (f"no permission to open {where} (owner {owner}, group {group}, mode {stat.S_IMODE(info.st_mode):04o}); "
            f"user {user} is in groups {', '.join(mine)}. Add the user to group {group} "
            f"or set GROUP in the udev rule, then restart")


def describe(interface: Any) -> str:
    """Name, type, device or target, and the radio settings for LoRa."""
    parts = [type(interface).__name__]
    port = getattr(interface, "port", None)
    if isinstance(port, str):
        parts.append(port)
    if getattr(interface, "target_ip", None):
        parts.append(f"{interface.target_ip}:{getattr(interface, 'target_port', '?')}")
    if getattr(interface, "frequency", None) and getattr(interface, "sf", None):
        parts.append(f"{interface.frequency / 1e6:.4f} MHz, BW {interface.bandwidth / 1e3:g} kHz, "
                     f"SF {interface.sf}, CR {interface.cr}, {interface.txpower} dBm")
    return f"{getattr(interface, 'name', '?')} ({', '.join(parts)})"


def log_interfaces(interfaces: Iterable[Any], shared_client: bool) -> int:
    """Write the report and return the number of interfaces that are up."""
    if shared_client:
        log.info("using the shared Reticulum instance of another program; its interfaces are not visible here")
        return 0
    up = total = 0
    for interface in list(interfaces):
        if type(interface).__name__.startswith("Local"):   # plumbing between programs on this host, not a network
            continue
        total += 1
        if getattr(interface, "online", False):
            up += 1
            log.info("interface up: %s", describe(interface))
            continue
        port = getattr(interface, "port", None)
        hint = device_hint(port) if isinstance(port, str) else None
        log.error("interface FAILED: %s: %s", describe(interface),
                  hint or "not online, see the Reticulum lines above; Reticulum keeps retrying")
    log.info("%d of %d interfaces up", up, total)
    if not up:
        log.warning("no active interface: nothing can be sent or received")
    return up
