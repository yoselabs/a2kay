from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

if TYPE_CHECKING:
    import builtins
    from _thread import LockType


@dataclass(frozen=True)
class Claim:
    job: str
    holder: str
    token: str


class SyncPointUnreachableError(Exception):
    pass


class Claims(Protocol):
    async def take(self, job: str, holder: str) -> Claim: ...

    async def release(self, claim: Claim) -> bool: ...

    async def list(self) -> builtins.list[Claim]: ...

    async def take_over(self, observed: Claim, holder: str) -> Claim | None: ...


@dataclass
class ClaimStore:
    claims: dict[str, Claim] = field(default_factory=dict)
    lock: LockType = field(default_factory=Lock)


class InMemoryClaims:
    def __init__(self, store: ClaimStore | None = None) -> None:
        self._store = store if store is not None else ClaimStore()

    async def take(self, job: str, holder: str) -> Claim:
        with self._store.lock:
            current = self._store.claims.get(job)
            if current is not None and current.holder != holder:
                return current
            claim = Claim(job=job, holder=holder, token=uuid4().hex)
            self._store.claims[job] = claim
            return claim

    async def release(self, claim: Claim) -> bool:
        with self._store.lock:
            current = self._store.claims.get(claim.job)
            if current is None or current.token != claim.token:
                return False
            del self._store.claims[claim.job]
            return True

    async def list(self) -> builtins.list[Claim]:
        with self._store.lock:
            return list(self._store.claims.values())

    async def take_over(self, observed: Claim, holder: str) -> Claim | None:
        with self._store.lock:
            current = self._store.claims.get(observed.job)
            if current is None or current.token != observed.token:
                return None
            claim = Claim(job=observed.job, holder=holder, token=uuid4().hex)
            self._store.claims[claim.job] = claim
            return claim
