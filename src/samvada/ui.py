"""Declarative UI nodes. Every front end (web, text, desktop) renders these itself,
so a plugin written once shows up everywhere without any JavaScript."""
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
class Field(Node):
    name: str = ""
    label: str = ""
    kind: str = "text"          # text | number | select | checkbox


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

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "children": [c.to_dict() for c in self.children]}
