"""The web base: where the owner's web UI is reached from, fixed when the server starts (a2kay-x7av).

``<base>/e/<kind>/<id>`` is the web link to an entity. The server states the pattern once, in its connect-time
instructions, and an agent writes the link for every entity it names; so the base is one address per server, not
one per request. It is the bind address, which is right for the owner on the same machine, or ``A2KAY_WEB_URL`` for
a server behind the operator's reverse proxy.

The proxy's ``X-Forwarded-Prefix`` still chooses the path prefix the page and the ``/e/`` redirect are mounted under
(:mod:`a2kay.transport.ui_static`); anything outside the small shape below is ignored, never copied into a link.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

#: The environment variable that sets the base: the public address of a server behind a reverse proxy.
WEB_URL_ENV = "A2KAY_WEB_URL"
_PREFIX = re.compile(r"/[A-Za-z0-9._~\-]+(?:/[A-Za-z0-9._~\-]+)*")
_WILDCARDS = frozenset({"", "0.0.0.0", "::"})  # noqa: S104 — names of a bind-all address, never bound here


def forwarded_prefix(headers: Mapping[str, str]) -> str:
    """The path prefix a reverse proxy mounts this server under (``/kay``), or ``""``; anything else is ignored."""
    prefix = headers.get("x-forwarded-prefix", "").strip().rstrip("/")
    return prefix if _PREFIX.fullmatch(prefix) else ""


def startup_web_url(host: str, port: int, *, override: str | None = None) -> str:
    """The base of this server's web UI: ``override`` if set, else the address it listens on.

    A wildcard bind (``0.0.0.0``, ``::``) is no address to open, so it becomes loopback.
    """
    pinned = (override or "").strip().rstrip("/")
    if pinned:
        return pinned
    name = "127.0.0.1" if host in _WILDCARDS else host
    return f"http://[{name}]:{port}" if ":" in name else f"http://{name}:{port}"


__all__ = ["WEB_URL_ENV", "forwarded_prefix", "startup_web_url"]
