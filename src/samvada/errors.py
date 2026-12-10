class UnknownDestination(Exception):
    """No announce has been received from this destination yet, so its identity is unknown."""


class BrowseError(Exception):
    """Fetching a page from a remote node failed. `code` is a stable API error code, `detail` a human text."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code, self.detail = code, detail
