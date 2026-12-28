from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

WEB_URL_ENV = "A2KAY_WEB_URL"
_PREFIX = re.compile(r"/[A-Za-z0-9._~\-]+(?:/[A-Za-z0-9._~\-]+)*")
_WILDCARDS = frozenset({"", "0.0.0.0", "::"})  # noqa: S104


def forwarded_prefix(headers: Mapping[str, str]) -> str:
    prefix = headers.get("x-forwarded-prefix", "").strip().rstrip("/")
    return prefix if _PREFIX.fullmatch(prefix) else ""


def startup_web_url(host: str, port: int, *, override: str | None = None) -> str:
    pinned = (override or "").strip().rstrip("/")
    if pinned:
        return pinned
    name = "127.0.0.1" if host in _WILDCARDS else host
    return f"http://[{name}]:{port}" if ":" in name else f"http://{name}:{port}"


__all__ = ["WEB_URL_ENV", "forwarded_prefix", "startup_web_url"]
