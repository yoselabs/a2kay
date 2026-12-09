"""The guard in front of every surface on the server's port: a page from elsewhere is refused.

The owner API (``/v1/<verb>``) and the UI (``/ui/``) answer ahead of the MCP app, so the MCP
app's own Host/Origin protection never sees them; nothing else gates them (no token, ADR 0066,
ADR 0078). Without this a DNS-rebound page reads the vault (a2kay-qh19).

The rule is the shelf's :class:`asgi_gate.BrowserGuard` (Host 421, Origin 403, cross-site 403);
this module only says which names and links this server has: ``A2KAY_ALLOWED_HOSTS``, and the pages a
click from another site (claude.ai on the web or a phone) may open (a2kay-es7d): the page (``/``,
``/ui``, ``/ui/``) and an entity's web link (``/e/<kind>/<id>``). The API, the MCP endpoint and the
page's own files stay refused.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from asgi_gate import BrowserGuard

if TYPE_CHECKING:
    from collections.abc import Sequence

    from asgi_gate import ASGIApp

#: What a click from another site may open: the page, and an entity's web link.
_LINK_PATHS = ("/", "/ui", "/ui/")
_LINK_PREFIXES = ("/e/",)


def browser_guard(app: ASGIApp, allowed_hosts: Sequence[str]) -> BrowserGuard:
    """``app`` behind the browser-page guard, with this server's listed names and link pages."""
    return BrowserGuard(app, allowed_hosts, link_paths=_LINK_PATHS, link_prefixes=_LINK_PREFIXES)


__all__ = ["browser_guard"]
