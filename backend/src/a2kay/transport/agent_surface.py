"""What the shared server's HTTP surface answers to: which ``Host`` names, and who a bridged call is.

The server holds no token. Loopback is reachable by every process of the same user, and those
already read and write the vault's files; for a remote server the network and the login in front
of it (the MCP gateway) are the boundary (ADR 0066, amended 2026-11-10). What stays is
Host/Origin protection, set on each HTTP surface by ``serve`` (a DNS-rebound page cannot drive a
verb), and the names a bridged call carries, so one agent's writes can be told from another's.
The job spoke keeps its own per-run lease (:mod:`a2kay.transport.spoke_auth`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

#: Who is behind ``a2kay bridge``: the bridge opens a fresh server session per request and
#: names itself after the MCP library, so without these every bridged write was ``mcp:mcp``
#: and one agent's writes could not be told from another's (bridge-names-its-session).
BRIDGE_SESSION_HEADER = "X-A2kay-Session"
BRIDGE_CLIENT_HEADER = "X-A2kay-Client"

#: Extra names the agent surface answers to in the ``Host`` header, comma-separated: the name
#: a container is reached by on its network (``a2kay``). Loopback and the bound address need none.
ALLOWED_HOSTS_ENV = "A2KAY_ALLOWED_HOSTS"


def allowed_hosts(env: Mapping[str, str]) -> list[str]:
    """The extra ``Host`` names ``A2KAY_ALLOWED_HOSTS`` lists, comma-separated, blanks dropped."""
    return [name for name in (part.strip() for part in env.get(ALLOWED_HOSTS_ENV, "").split(",")) if name]


__all__ = ["ALLOWED_HOSTS_ENV", "BRIDGE_CLIENT_HEADER", "BRIDGE_SESSION_HEADER", "allowed_hosts"]
