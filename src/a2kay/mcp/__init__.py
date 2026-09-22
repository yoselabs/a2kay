"""MCP plumbing — a2kay's wired routers, served as an MCP server.

- :mod:`~a2kay.mcp.server` — composes :class:`a2kay.app.Components` onto a plain
  ``fastmcp.FastMCP``, plus the internal spoke server.
- :mod:`~a2kay.mcp.endpoint` — where the endpoint lives (loopback TCP + token), how to
  serve one and how to reach one.
- :mod:`~a2kay.mcp.resources` — entities as readable ``kay://entity/...`` MCP resources.
- :mod:`~a2kay.mcp.spoke_auth` — the lease-token gate on the internal spoke.

Deliberately NOT here: ``a2kay.verb_derivation``, which reads the three fields off a
router's ``tools`` for the CLI surface as much as this one — it belongs to no single
surface, so grouping it under this one would have been a lie about who it serves.

The package name shadows the MCP SDK's own top-level ``mcp`` only in appearance: Python
resolves absolute imports, so ``import mcp`` inside these modules still reaches the SDK.
"""
