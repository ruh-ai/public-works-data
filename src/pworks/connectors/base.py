"""Connector interface. One connector per platform; each source row points at a connector + config."""
from __future__ import annotations

from typing import Iterable

from ..fetch import Fetcher
from ..model import Listing


class Connector:
    platform: str = ""
    # Re-fetch detail pages for listings due within this many days on every crawl (addenda/Q&A happen late).
    hot_days: int = 14

    def __init__(self, source: dict):
        self.source = source
        self.config = source.get("config") or {}

    def list(self, http: Fetcher) -> Iterable[Listing]:
        """Yield summary listings (cheap: ideally one or a few requests for the whole source)."""
        raise NotImplementedError

    def detail(self, http: Fetcher, listing: Listing) -> Listing:
        """Fill documents/participants/description. Called only for new, changed or hot listings."""
        return listing


_REGISTRY: dict[str, type[Connector]] = {}


def register(cls: type[Connector]) -> type[Connector]:
    _REGISTRY[cls.platform] = cls
    return cls


def get(platform: str) -> type[Connector]:
    from . import load_all  # noqa: F401  (ensures modules are imported)
    if platform not in _REGISTRY:
        raise KeyError(f"no connector for platform {platform!r}; have {sorted(_REGISTRY)}")
    return _REGISTRY[platform]


def platforms() -> list[str]:
    from . import load_all  # noqa: F401
    return sorted(_REGISTRY)
