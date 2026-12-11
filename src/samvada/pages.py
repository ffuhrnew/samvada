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
# Files offered for download: any plain file name (spaces allowed), a bit more room than pages.
FILE_NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._ -]{0,99}$")
MAX_FILE_BYTES = 500_000

DEFAULT_INDEX = """>Welcome

This node is hosted by samvada.

Edit this page (index.mu) from your front end, or add more pages next to it.
"""


class InvalidPageName(ValueError):
    pass


class PageTooLarge(ValueError):
    pass


class NodePages:
    """A folder of files that a hosted node serves. By default `.mu` pages; `NodePages.for_files()` makes a folder of
    arbitrary downloadable files with the same safety rules."""

    def __init__(self, folder: Path, name_re: re.Pattern = NAME_RE, max_bytes: int = MAX_PAGE_BYTES) -> None:
        self.folder, self.name_re, self.max_bytes = Path(folder), name_re, max_bytes

    @classmethod
    def for_files(cls, folder: Path) -> "NodePages":
        return cls(folder, FILE_NAME_RE, MAX_FILE_BYTES)

    def _path(self, name: str) -> Path:
        if not isinstance(name, str) or not self.name_re.fullmatch(name):
            raise InvalidPageName(name)
        return self.folder / name

    def names(self) -> list[str]:
        """Names of all valid pages, sorted. Files with other names in the folder are ignored."""
        if not self.folder.is_dir():
            return []
        return sorted(p.name for p in self.folder.iterdir() if p.is_file() and not p.name.startswith(".") and self.name_re.fullmatch(p.name))

    def listing(self) -> list[dict]:
        out = []
        for name in self.names():
            st = (self.folder / name).stat()
            out.append({"name": name, "size": st.st_size, "modified": st.st_mtime})
        return out

    def read(self, name: str) -> bytes:
        """Raw bytes of a page. Raises FileNotFoundError if it does not exist."""
        return self._path(name).read_bytes()

    def open_binary(self, name: str):
        """An open file handle (io.BufferedReader). Reticulum needs exactly this type to send a file as a resource."""
        return self._path(name).open("rb")

    def write(self, name: str, content: str) -> None:
        self.write_bytes(name, content.encode("utf-8"))

    def write_bytes(self, name: str, data: bytes) -> None:
        if len(data) > self.max_bytes:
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
