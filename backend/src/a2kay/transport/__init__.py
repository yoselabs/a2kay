"""How a2kay's processes talk: ASGI types, the MCP endpoint, spoke and server auth,
version identity.

Below ``services``, beside ``wire``. The entrypoints that serve and connect (``serve``,
``__main__``, the desktop supervisor, the MCP surface) and the service that drives the
job spoke (``services.jobs.spoke_client``) all use these; none of them may import an
entrypoint to get them. Moved out of ``mcp/`` and ``owner/``, which each held one piece
of transport beside their own level (architecture review candidate 3).
"""
