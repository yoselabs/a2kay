"""Lease registry — a2kay's process-local live set behind the spoke's auth.

The internal spoke authenticates first-party callers by resolving each request's
token against this consumer-owned live set (``spoke_auth.LeaseTokenMiddleware``
calls :meth:`LeaseRegistry.resolve` on **every** request). a2kay owns both the
mechanism and the table now.

The runner mints a lease when it spawns a job and revokes it when the job exits.
Because resolution is per-request:

- **No TTL.** A day-long job presents the same token across its whole run; each
  call re-resolves against the live set, so a valid lease never expires mid-span.
- **Instant revocation.** Dropping a token from the set fails the next call.

Lease tokens live only in the running ``serve`` process — never written to the
vault or any synced/derived file (``job-spoke``: "tokens are not persisted").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from asgi_token_gate import LeaseSet

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_ISSUER = "a2kay-runner"


@dataclass(frozen=True, slots=True)
class Principal:
    """A resolved first-party identity — who is behind a lease token.

    Minted by :class:`LeaseRegistry` and returned by :meth:`~LeaseRegistry.resolve`
    to gate the internal spoke. a2kay-owned (the framework-neutral identity record
    the framework-neutral identity record previously supplied externally); the shape is preserved so the
    fields remain available to future authorize/audit consumers.
    """

    subject: str
    scopes: frozenset[str]
    claims: Mapping[str, Any] = field(default_factory=dict)
    issued_by: str = ""
    raw_token: str | None = None


class LeaseRegistry:
    """The live ``token -> Principal`` set: the shelf's ``asgi-token-gate`` lease set, with
    a2kay's principal minted into it.

    One registry per ``serve`` process. Never serialized; dropping the process drops every
    lease. Resolution is a constant-time scan (same secret and threat model as the
    agent-surface token, ``transport/server_token.py``).
    """

    def __init__(self) -> None:
        self._leases: LeaseSet[Principal] = LeaseSet()

    def mint(self, *, scopes: Iterable[str], subject: str, claims: Mapping[str, Any] | None = None) -> str:
        """Mint a lease for ``subject`` with least-privilege ``scopes``; return its token.

        The runner holds the token for the job's lifetime and calls :meth:`revoke` at exit.
        """
        return self._leases.mint(Principal(subject=subject, scopes=frozenset(scopes), claims=dict(claims or {}), issued_by=_ISSUER))

    def revoke(self, token: str) -> None:
        """Drop ``token`` from the live set (idempotent). Effective on the next call."""
        self._leases.revoke(token)

    def resolve(self, token: str) -> Principal | None:
        """The ``Principal`` for ``token``, or ``None`` if unknown / revoked."""
        return self._leases.resolve(token)
