"""What the core hands to a plugin. Plugins never touch core internals directly."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any
from .events import EventBus


@dataclass
class Context:
    plugin_name: str
    bus: EventBus
    config: dict[str, Any] = field(default_factory=dict)
    # Added in milestone M1 (stable API surface, versioned by PLUGIN_API_VERSION):
    #   ctx.lxmf.send(...), ctx.lxmf.conversations(), ctx.rns.path(...),
    #   ctx.db (tables prefixed plg_<name>_), ctx.storage_path, ctx.log
