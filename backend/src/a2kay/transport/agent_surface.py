from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

BRIDGE_SESSION_HEADER = "X-A2kay-Session"
BRIDGE_CLIENT_HEADER = "X-A2kay-Client"

ALLOWED_HOSTS_ENV = "A2KAY_ALLOWED_HOSTS"


def allowed_hosts(env: Mapping[str, str]) -> list[str]:
    return [name for name in (part.strip() for part in env.get(ALLOWED_HOSTS_ENV, "").split(",")) if name]


__all__ = ["ALLOWED_HOSTS_ENV", "BRIDGE_CLIENT_HEADER", "BRIDGE_SESSION_HEADER", "allowed_hosts"]
