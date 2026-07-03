"""Lease registry — a2kay's process-local live set behind the spoke's auth.

a2kit 0.44's internal spoke (ADR-0029) authenticates first-party callers with
``TokenAuth(resolve=...)``, calling ``resolve(token)`` on **every** request
against a consumer-owned live set. a2kit ships the mechanism; a2kay owns the
table. This is that table.

The runner mints a lease when it spawns a job and revokes it when the job exits.
Because resolution is per-request:

- **No TTL.** A day-long job presents the same token across its whole run; each
  call re-resolves against the live set, so a valid lease never expires mid-span.
- **Instant revocation.** Dropping a token from the set fails the next call.

Lease tokens live only in the running ``serve`` process — never written to the
vault or any synced/derived file (``job-spoke``: "tokens are not persisted").
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable

from a2kit.packages.context import Principal

_ISSUER = "a2kay-runner"


class LeaseRegistry:
    """An in-memory ``token -> Principal`` set with mint / revoke / resolve.

    One registry per ``serve`` process. The mapping is held in a plain dict and
    is never serialized; dropping the process drops every lease.
    """

    def __init__(self) -> None:
        self._leases: dict[str, Principal] = {}

    def mint(self, *, scopes: Iterable[str], subject: str) -> str:
        """Mint a lease for ``subject`` with least-privilege ``scopes``; return its token.

        The token is a fresh ``secrets.token_urlsafe(32)`` — unguessable and
        unique. The runner holds the token for the job's lifetime and calls
        :meth:`revoke` at exit.
        """
        token = secrets.token_urlsafe(32)
        self._leases[token] = Principal(
            subject=subject,
            scopes=frozenset(scopes),
            claims={},
            issued_by=_ISSUER,
        )
        return token

    def revoke(self, token: str) -> None:
        """Drop ``token`` from the live set (idempotent). Effective on the next call."""
        self._leases.pop(token, None)

    def resolve(self, token: str) -> Principal | None:
        """Return the ``Principal`` for ``token``, or ``None`` if unknown / revoked.

        This is the per-request closure handed to ``TokenAuth(resolve=...)``.
        """
        return self._leases.get(token)
