"""The local-owner bridge — one long-lived ``serve`` process, and how a client reaches it.

DuckDB is single-writer, so exactly one process may hold a vault's sidecars. Everything
here exists to make that one process reliable and addressable:

- :mod:`~a2kay.owner.daemon` — the supervisor that spawns ``a2kay serve`` as a child and
  decides ``up``/``down``/``skewed``.
- :mod:`~a2kay.owner.login_item` — the macOS LaunchAgent that keeps the supervisor alive
  across login and reboot. The two layers compose: launchd → supervisor → serve child.
- :mod:`~a2kay.owner.token` — the bearer token gating the agent surface, since loopback
  TCP is reachable by any same-host process.
- :mod:`~a2kay.owner.version` — the orderable build identity and the attach-time
  version-skew handshake, because the server can outlive a ``git pull``.
- :mod:`~a2kay.owner.attach_recipe` — the ``.mcp.json`` entry a client needs, minted in
  one place rather than hand-edited.

These were five top-level modules whose only shared marker was the ``owner bridge §N``
note in each docstring (a2kay-641.8). How the endpoint is served and reached is
:mod:`a2kay.mcp`; this is who owns it.
"""
