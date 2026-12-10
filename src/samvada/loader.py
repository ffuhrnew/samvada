"""Finds plugins in plugin folders and via the `samvada.plugins` entry-point group."""
from __future__ import annotations
import importlib.util
import json
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

from . import PLUGIN_API_VERSION
from .plugin import Plugin


@dataclass
class LoadedPlugin:
    """A plugin found on disk or via entry point: its manifest (plugin.json), the Plugin object, where it came from."""
    manifest: dict[str, Any]
    plugin: Plugin
    source: str


def _check(manifest: dict[str, Any], where: str) -> None:
    """Reject plugins with an incomplete manifest or for another plugin API major version (fail early, clearly)."""
    for key in ("name", "version", "api"):
        if key not in manifest:
            raise ValueError(f"{where}: manifest is missing {key!r}")
    if manifest["api"] != PLUGIN_API_VERSION:
        raise ValueError(f"{where}: needs plugin API {manifest['api']}, core has {PLUGIN_API_VERSION}")


def load_folder(folder: Path) -> LoadedPlugin:
    """Load folder/plugin.json + folder/plugin.py. The module must expose `plugin = Plugin(...)`."""
    manifest = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
    _check(manifest, str(folder))
    spec = importlib.util.spec_from_file_location(f"samvada_plugin_{manifest['name']}", folder / "plugin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    plugin = getattr(module, "plugin", None)
    if not isinstance(plugin, Plugin):
        raise ValueError(f"{folder}: plugin.py must define `plugin = Plugin(...)`")
    return LoadedPlugin(manifest, plugin, str(folder))


def discover(dirs: list[Path]) -> tuple[list[LoadedPlugin], list[str]]:
    """Find all plugins: sub-folders of the given dirs, then installed packages in the `samvada.plugins`
    entry-point group. A broken plugin is reported in the error list and skipped; it never stops the core."""
    loaded, errors = [], []
    for base in dirs:
        if not base.is_dir():
            continue
        for folder in sorted(p for p in base.iterdir() if (p / "plugin.json").exists()):
            try:
                loaded.append(load_folder(folder))
            except Exception as exc:
                errors.append(f"{folder.name}: {exc}")
    for ep in metadata.entry_points(group="samvada.plugins"):
        try:
            obj = ep.load()
            _check(obj.manifest, ep.name)
            loaded.append(LoadedPlugin(obj.manifest, obj.plugin, f"entry-point:{ep.name}"))
        except Exception as exc:
            errors.append(f"{ep.name}: {exc}")
    return loaded, errors
