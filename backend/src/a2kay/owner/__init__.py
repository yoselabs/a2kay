"""The local-owner bridge — one long-lived ``serve`` process, and how a client reaches it.

Exactly one process owns a vault's sidecars (the owner lock, ``core.vault.owner_lock``). Everything
here exists to make that one process reliable and addressable:

- :mod:`~a2kay.owner.daemon` — the supervisor that spawns ``a2kay serve`` as a child and
  decides ``up``/``down``/``skewed``.
- :mod:`~a2kay.owner.login_item` — the macOS LaunchAgent that keeps the supervisor alive
  across login and reboot. The two layers compose: launchd → supervisor → serve child.
- :mod:`~a2kay.owner.update` — ``a2kay owner-update``: a checkout to origin/main, reinstalled, restarted and checked.
- :mod:`~a2kay.owner.attach_recipe` — the ``.mcp.json`` entry a client needs, minted in
  one place rather than hand-edited.

An entrypoint: the desktop supervisor, above the composition root. The pieces ``serve``
and the MCP surface also need — the surface's Host names and bridge headers, and the build
identity with its version-skew handshake — are transport, in :mod:`a2kay.transport`
(``agent_surface``, ``version``), so ``serve`` never imports the supervisor for them.
"""
