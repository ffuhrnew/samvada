"""Compatibility shim for slow RNode firmware (pinned to rns 1.6.2).

What: gives Reticulum's RNodeInterface more time to confirm the radio settings of a USB-attached RNode.
Why:  RNodeInterface.initRadio sends eight KISS commands back to back and validateRadioState then waits only
      0.25 s (serial) before comparing what the board reported. Some boards (seen: Seeed XIAO ESP32-S3 + Wio-SX1262,
      RNode firmware 1.75, on a Pi Zero 2 W) need longer, and the start fails with "Bandwidth/TX power/Spreading
      factor/Radio state mismatch" although the board answers every command correctly when asked slowly.
How:  wrap validateRadioState so it sleeps the extra time first, then runs Reticulum's own check unchanged.
      Bluetooth and TCP RNodes already wait longer in Reticulum itself and are left alone.
Control: environment variable SAMVADA_RNODE_VALIDATE_WAIT = total wait in seconds (default 2.0, 0 switches it off).
"""
from __future__ import annotations
import logging
import os
import time

log = logging.getLogger("samvada.rnode")

DEFAULT_WAIT = 2.0
SERIAL_WAIT = 0.25          # what Reticulum 1.6.2 waits by itself on a serial RNode


def wait_from_env(env: dict[str, str] | None = None) -> float:
    """Read the wanted total wait; a bad value falls back to the default instead of stopping the core."""
    raw = (env if env is not None else os.environ).get("SAMVADA_RNODE_VALIDATE_WAIT", "")
    try:
        return max(0.0, float(raw)) if raw.strip() else DEFAULT_WAIT
    except ValueError:
        log.warning("ignoring SAMVADA_RNODE_VALIDATE_WAIT=%r (not a number)", raw)
        return DEFAULT_WAIT


def apply(wait: float | None = None) -> bool:
    """Install the wrapper once. Returns True if it was installed now, False if off, already done or not possible."""
    wait = wait_from_env() if wait is None else wait
    if wait <= SERIAL_WAIT:
        return False
    try:
        from RNS.Interfaces.RNodeInterface import RNodeInterface
    except Exception:           # a different Reticulum without this class: leave everything as it is
        log.warning("RNodeInterface not found, RNode wait not adjusted")
        return False
    original = RNodeInterface.validateRadioState
    if getattr(original, "_samvada_wrapped", False):
        return False

    def validate(self):
        # Only plain serial RNodes: Reticulum already waits 1 s for Bluetooth and 1.5 s for TCP.
        if not getattr(self, "use_ble", False) and not getattr(self, "use_tcp", False):
            time.sleep(wait - SERIAL_WAIT)       # Reticulum adds its own 0.25 s on top
        return original(self)

    validate._samvada_wrapped = True             # type: ignore[attr-defined]
    RNodeInterface.validateRadioState = validate
    log.info("RNode radio validation waits %.2f s (SAMVADA_RNODE_VALIDATE_WAIT)", wait)
    return True
