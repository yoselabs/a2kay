"""The web base: where the owner's web UI is reached from, as the caller reached this server (a2kay-es7d).

``<base>/e/<kind>/<id>`` is the web link to an entity. The base is read off the request, so a caller on
loopback gets ``http://localhost:7842`` and one behind the operator's reverse proxy gets the public
address, with no setting to make. ``Host`` has already passed the browser guard's allow-list
(:mod:`a2kay.transport.browser_guard`) before a request gets here; the proxy's ``X-Forwarded-Proto`` and
``X-Forwarded-Prefix`` only choose the scheme and the path prefix, and anything outside the small set of
shapes below is ignored, never copied into a link.

``A2KAY_WEB_URL`` overrides all of it, for a proxy that rewrites the headers.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

#: The environment variable that overrides the derived base.
WEB_URL_ENV = "A2KAY_WEB_URL"
_HOST = re.compile(r"[A-Za-z0-9.\-]+(?::\d{1,5})?|\[[0-9A-Fa-f:.]+\](?::\d{1,5})?")
_PREFIX = re.compile(r"/[A-Za-z0-9._~\-]+(?:/[A-Za-z0-9._~\-]+)*")
_SCHEMES = frozenset({"http", "https"})


def forwarded_prefix(headers: Mapping[str, str]) -> str:
    """The path prefix a reverse proxy mounts this server under (``/kay``), or ``""``; anything else is ignored."""
    prefix = headers.get("x-forwarded-prefix", "").strip().rstrip("/")
    return prefix if _PREFIX.fullmatch(prefix) else ""


def web_base(headers: Mapping[str, str], *, override: str | None = None) -> str | None:
    """The base of this server's web UI for a caller whose request carried ``headers`` (lower-case names).

    ``None`` when there is nothing to build it from: no request (stdio, a job, a test) and no override.
    """
    pinned = (override or "").strip().rstrip("/")
    if pinned:
        return pinned
    host = headers.get("host", "").strip()
    if _HOST.fullmatch(host) is None:
        return None
    scheme = headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return f"{scheme if scheme in _SCHEMES else 'http'}://{host}{forwarded_prefix(headers)}"


__all__ = ["WEB_URL_ENV", "forwarded_prefix", "web_base"]
