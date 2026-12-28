from __future__ import annotations

from typing import TYPE_CHECKING

from asgi_gate import BrowserGuard

from a2kay.transport.ui_static import is_page_route

if TYPE_CHECKING:
    from collections.abc import Sequence

    from asgi_gate import ASGIApp

_LINK_PATHS = ("/", "/ui")
_LINK_PREFIXES = ("/e/",)


def browser_guard(app: ASGIApp, allowed_hosts: Sequence[str]) -> BrowserGuard:
    return BrowserGuard(app, allowed_hosts, link_paths=_LINK_PATHS, link_prefixes=_LINK_PREFIXES, link_match=is_page_route)


__all__ = ["browser_guard"]
