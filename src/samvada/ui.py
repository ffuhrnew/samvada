"""Declarative UI nodes. Every front end (web, text, desktop, ...) draws these itself, so a plugin written once shows
up everywhere without any JavaScript or terminal code.

A page is a title plus a list of nodes. Each node turns into a plain dict with a `type` key (the lowercase class name)
via `to_dict()`; that dict is what `GET /api/v1/plugins/{name}/page` returns and what front ends read.
Front ends must ignore node types and keys they do not know, so new nodes can be added without breaking old front ends.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Node:
    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["type"] = type(self).__name__.lower()
        return d


@dataclass
class Heading(Node):
    text: str = ""


@dataclass
class Text(Node):
    text: str = ""


@dataclass
class Micron(Node):
    source: str = ""            # raw Micron markup, rendered by each front end


@dataclass
class Table(Node):
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)


@dataclass
class KeyValue(Node):
    """A short list of labelled facts, e.g. status values: [("Hops", 2), ("Seen", "5 min ago")]."""
    items: list[tuple[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"type": "keyvalue", "items": [{"key": str(k), "value": v} for k, v in self.items]}


@dataclass
class Bullets(Node):
    """A plain list of text lines."""
    items: list[str] = field(default_factory=list)


@dataclass
class Progress(Node):
    """A progress bar. `value` runs from 0.0 to 1.0; use None when the progress is unknown."""
    value: float | None = None
    label: str = ""


@dataclass
class Divider(Node):
    pass


@dataclass
class Button(Node):
    """A button that runs a plugin action (without a form). `values` is passed to the action as if it were form input."""
    label: str = ""
    action: str = ""
    values: dict[str, Any] = field(default_factory=dict)


@dataclass
class Field(Node):
    name: str = ""
    label: str = ""
    kind: str = "text"          # text | number | multiline | password | checkbox | select
    options: list[Any] = field(default_factory=list)   # for kind="select": strings or (value, label) pairs
    default: Any = None
    help: str = ""              # one line of hint text under the field

    def to_dict(self) -> dict[str, Any]:
        d = {"type": "field", "name": self.name, "label": self.label, "kind": self.kind}
        if self.kind == "select":
            # Normalise to [{"value", "label"}] so a front end has one shape to handle.
            d["options"] = [{"value": o[0], "label": o[1]} if isinstance(o, (tuple, list)) else {"value": o, "label": str(o)}
                            for o in self.options]
        if self.default is not None:
            d["default"] = self.default
        if self.help:
            d["help"] = self.help
        return d


@dataclass
class Form(Node):
    action: str = ""            # plugin action id, called with the form values
    fields: list[Field] = field(default_factory=list)
    submit: str = "Send"

    def to_dict(self) -> dict[str, Any]:
        return {"type": "form", "action": self.action, "submit": self.submit,
                "fields": [f.to_dict() for f in self.fields]}


@dataclass
class Page:
    title: str = ""
    children: list[Node] = field(default_factory=list)
    refresh_seconds: int = 0    # > 0: the front end reloads this page every so many seconds (live values)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"title": self.title, "children": [c.to_dict() for c in self.children]}
        if self.refresh_seconds:
            d["refresh_seconds"] = self.refresh_seconds
        return d
