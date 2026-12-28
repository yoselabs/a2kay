from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from asgi_gate import LeaseSet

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
    claims: Mapping[str, object] = field(default_factory=dict)
    issued_by: str = ""
    raw_token: str | None = None


class LeaseRegistry:
    def __init__(self) -> None:
        self._leases: LeaseSet[Principal] = LeaseSet()

    def mint(self, *, scopes: Iterable[str], subject: str, claims: Mapping[str, object] | None = None) -> str:
        return self._leases.mint(Principal(subject=subject, scopes=frozenset(scopes), claims=dict(claims or {}), issued_by=_ISSUER))

    def revoke(self, token: str) -> None:
        self._leases.revoke(token)

    def resolve(self, token: str) -> Principal | None:
        return self._leases.resolve(token)
