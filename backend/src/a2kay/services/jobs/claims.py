from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from threading import Lock
from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

import git_porcelain as git
from pydantic import BaseModel, ValidationError

if TYPE_CHECKING:
    import builtins
    from _thread import LockType
    from collections.abc import Awaitable, Callable, Mapping
    from pathlib import Path


@dataclass(frozen=True)
class Claim:
    job: str
    holder: str
    token: str


class SyncPointUnreachableError(Exception):
    def __init__(self, message: str, *, outage: bool = False) -> None:
        super().__init__(message)
        self.outage = outage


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


_PREFIX = "refs/a2kay/claims/"
_TIMEOUT = 15.0
_IDENTITY = git.Identity("a2kay-job-claims", "job-claims@a2kay.invalid")


class _ClaimMessage(BaseModel):
    job: str
    holder: str
    nonce: str


class GitClaims:
    def __init__(self, vault: Path, *, lock: LockType | None = None) -> None:
        self._vault = vault
        self._local = InMemoryClaims()
        self._lock = lock if lock is not None else Lock()

    async def take(self, job: str, holder: str) -> Claim:
        return await self._dispatch(lambda remote, ambient: self._take(remote, ambient, job, holder), lambda: self._local.take(job, holder))

    async def release(self, claim: Claim) -> bool:
        return await self._dispatch(
            lambda remote, ambient: self._push(remote, ambient, claim.job, None, claim.token), lambda: self._local.release(claim)
        )

    async def list(self) -> builtins.list[Claim]:
        return await self._dispatch(self._list, self._local.list)

    async def take_over(self, observed: Claim, holder: str) -> Claim | None:
        return await self._dispatch(
            lambda remote, ambient: self._replace(remote, ambient, observed, holder), lambda: self._local.take_over(observed, holder)
        )

    async def _dispatch[T](self, operation: Callable[[str, Mapping[str, str]], T], local: Callable[[], Awaitable[T]]) -> T:
        ambient = dict(os.environ)
        try:
            remote = await asyncio.to_thread(self._remote, ambient)
            if remote is None:
                return await local()
            return await asyncio.to_thread(self._locked, operation, remote, ambient)
        except git.GitError as exc:
            outage = git.classify_remote_failure(exc.output or str(exc)) == "offline"
            raise SyncPointUnreachableError(str(exc), outage=outage) from exc
        except TimeoutError as exc:
            raise SyncPointUnreachableError(str(exc)) from exc

    def _locked[T](self, operation: Callable[[str, Mapping[str, str]], T], remote: str, ambient: Mapping[str, str]) -> T:
        if not self._lock.acquire(timeout=_TIMEOUT):
            msg = "timed out waiting for the vault remote lock"
            raise SyncPointUnreachableError(msg)
        try:
            return operation(remote, ambient)
        finally:
            self._lock.release()

    def _remote(self, ambient: Mapping[str, str]) -> str | None:
        if ambient.get("A2KAY_HISTORY_REMOTE", "").lower() == "off" or not git.is_repo(self._vault):
            return None
        repo = git.RealRepo(self._vault, ambient=ambient)
        branch = repo.try_run(self._vault, "symbolic-ref", "--quiet", "--short", "HEAD", timeout=_TIMEOUT)
        if branch.rc == 1:
            return None
        if branch.rc:
            self._run(ambient, "symbolic-ref", "--quiet", "--short", "HEAD")
        name = branch.out.strip()
        upstream = repo.try_run(self._vault, "config", "--get", f"branch.{name}.merge", timeout=_TIMEOUT)
        remote = repo.try_run(self._vault, "config", "--get", f"branch.{name}.remote", timeout=_TIMEOUT)
        if upstream.rc == 1 or remote.rc == 1:
            return None
        if upstream.rc or remote.rc:
            msg = "cannot read the vault upstream"
            raise SyncPointUnreachableError(msg)
        target = remote.out.strip()
        if target == ".":
            return None
        url = repo.try_run(self._vault, "remote", "get-url", "--", target, timeout=_TIMEOUT)
        if url.rc:
            return None
        return target

    def remote(self, ambient: Mapping[str, str]) -> str | None:
        return self._remote(ambient)

    def _run(self, ambient: Mapping[str, str], *args: str) -> str:
        return git.run_git(self._vault, *args, ambient=ambient, timeout=_TIMEOUT)

    def _refs(self, remote: str, ambient: Mapping[str, str], pattern: str) -> dict[str, str]:
        rows = self._run(ambient, "ls-remote", "--refs", "--", remote, pattern)
        return {name: token for token, name in (row.split("\t", 1) for row in rows.splitlines())}

    def _read(self, remote: str, ambient: Mapping[str, str], job: str, token: str) -> Claim:
        self._run(ambient, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--refmap=", "--", remote, token)
        try:
            message = _ClaimMessage.model_validate_json(self._run(ambient, "show", "-s", "--format=%B", token, "--"))
        except ValidationError as exc:
            msg = f"invalid claim message for {job}"
            raise SyncPointUnreachableError(msg) from exc
        if message.job != job:
            msg = f"claim ref disagrees with its job: {job}"
            raise SyncPointUnreachableError(msg)
        return Claim(job=job, holder=message.holder, token=token)

    def _current(self, remote: str, ambient: Mapping[str, str], job: str) -> Claim | None:
        ref = _PREFIX + job
        token = self._refs(remote, ambient, ref).get(ref)
        return self._read(remote, ambient, job, token) if token is not None else None

    def _new(self, ambient: Mapping[str, str], job: str, holder: str) -> Claim:
        message = _ClaimMessage(job=job, holder=holder, nonce=uuid4().hex)
        token = git.empty_commit(
            self._vault, message.model_dump_json(), ambient=ambient, author=_IDENTITY, committer=_IDENTITY, timeout=_TIMEOUT
        )
        return Claim(job=job, holder=holder, token=token)

    def _push(self, remote: str, ambient: Mapping[str, str], job: str, token: str | None, expected: str | None) -> bool:
        result = git.push_refs(
            self._vault,
            remote,
            [git.RefLease(_PREFIX + job, token, expected)],
            ambient=ambient,
            timeout=_TIMEOUT,
        )
        return isinstance(result[0], git.RefTaken)

    def _take(self, remote: str, ambient: Mapping[str, str], job: str, holder: str) -> Claim:
        claim = self._new(ambient, job, holder)
        if self._push(remote, ambient, job, claim.token, None):
            return claim
        for _ in range(3):
            current = self._current(remote, ambient, job)
            if current is not None:
                if current.holder != holder:
                    return current
                replacement = self._replace(remote, ambient, current, holder)
                if replacement is not None:
                    return replacement
            else:
                claim = self._new(ambient, job, holder)
                if self._push(remote, ambient, job, claim.token, None):
                    return claim
        current = self._current(remote, ambient, job)
        if current is not None and current.holder != holder:
            return current
        msg = f"claim for {job} kept moving"
        raise SyncPointUnreachableError(msg)

    def _replace(self, remote: str, ambient: Mapping[str, str], observed: Claim, holder: str) -> Claim | None:
        claim = self._new(ambient, observed.job, holder)
        return claim if self._push(remote, ambient, observed.job, claim.token, observed.token) else None

    def _list(self, remote: str, ambient: Mapping[str, str]) -> builtins.list[Claim]:
        refs = self._refs(remote, ambient, _PREFIX + "*")
        return [self._read(remote, ambient, ref.removeprefix(_PREFIX), token) for ref, token in refs.items()]
