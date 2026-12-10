"""The pages a hosted NomadNet node serves: plain Micron files in one folder.

This module knows nothing about Reticulum. It only manages files safely, so the HTTP API (to edit pages) and the
node host (to serve them) share one small, easy to test piece of code.
"""
from __future__ import annotations
import re
import time
from pathlib import Path

# Page names are plain file names ending in .mu. The strict pattern keeps a request such as "../../etc/passwd" from
# ever reaching the file system: only letters, digits, dot, dash and underscore are allowed, and no leading dot.
NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,63}\.mu$")
MAX_PAGE_BYTES = 200_000          # a page travels over radio links, so keep it small

DEFAULT_INDEX = """>Welcome

This node is hosted by samvada.

Edit this page (index.mu) from your front end, or add more pages next to it.
"""


class InvalidPageName(ValueError):
    pass


class PageTooLarge(ValueError):
    pass


class NodePages:
    """A folder of `.mu` pages."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)

    def _path(self, name: str) -> Path:
        if not isinstance(name, str) or not NAME_RE.match(name):
            raise InvalidPageName(name)
        return self.folder / name

    def names(self) -> list[str]:
        """Names of all valid pages, sorted. Files with other names in the folder are ignored."""
        if not self.folder.is_dir():
            return []
        return sorted(p.name for p in self.folder.iterdir() if p.is_file() and NAME_RE.match(p.name))

    def listing(self) -> list[dict]:
        out = []
        for name in self.names():
            st = (self.folder / name).stat()
            out.append({"name": name, "size": st.st_size, "modified": st.st_mtime})
        return out

    def read(self, name: str) -> bytes:
        """Raw bytes of a page. Raises FileNotFoundError if it does not exist."""
        return self._path(name).read_bytes()

    def write(self, name: str, content: str) -> None:
        data = content.encode("utf-8")
        if len(data) > MAX_PAGE_BYTES:
            raise PageTooLarge(name)
        path = self._path(name)
        self.folder.mkdir(parents=True, exist_ok=True)
        # Write to a temporary file first and rename it, so a request never sees a half written page.
        tmp = path.with_name(f".{name}.{time.time_ns()}.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def delete(self, name: str) -> bool:
        path = self._path(name)
        if not path.exists():
            return False
        path.unlink()
        return True

    def ensure_index(self) -> None:
        """A node without any page would answer every visitor with an error; make sure index.mu exists."""
        if not (self.folder / "index.mu").exists():
            self.write("index.mu", DEFAULT_INDEX)
