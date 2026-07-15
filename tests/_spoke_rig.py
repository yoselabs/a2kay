"""Stand up a2kay's internal spoke over a UDS for the e2e rigs (sunset Phase 5).

The internal ``api``-surface FastMCP server shares the caller's ``Components``
(one store handle) and is gated by the lease-token middleware over the same
``c.leases`` a job's lease is minted against — the exact stack ``serve.py``
co-resides. Serve it with ``a2kay.uds_transport.serve_over_uds``.
"""

from __future__ import annotations

from typing import Any

from a2kay.fastmcp_server import build_internal_server
from a2kay.spoke_auth import LeaseTokenMiddleware
from a2kay.uds_transport import MCP_PATH


def spoke_app(c: Any) -> Any:
    """The internal FastMCP app (api surface) wrapped in the lease-token gate."""
    internal = build_internal_server(c)
    return LeaseTokenMiddleware(
        internal.http_app(path=MCP_PATH, host_origin_protection=False),
        c.leases,
    )
