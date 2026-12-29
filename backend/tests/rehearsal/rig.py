from __future__ import annotations

from asyncio import run
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, override, runtime_checkable

import pytest
from git_porcelain.testing import git

from a2kay.core.calls.call_context import Call, as_job
from a2kay.core.files import frontmatter_io
from a2kay.core.typed_errors import VaultLockedError
from a2kay.services.jobs import claims as claims_module
from a2kay.services.jobs.claims import Claim, ClaimStore, InMemoryClaims, SyncPointUnreachableError
from a2kay.services.jobs.history import JobRunResult
from a2kay.services.jobs.manifest import JobMeta

if TYPE_CHECKING:
    import builtins
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.services.jobs.claims import Claims
    from a2kay.wire.models import HistorySyncResult


class MergeRuleUnmetError(AssertionError):
    pass


class ClaimsRuleUnmetError(AssertionError):
    pass


class OfflineRuleUnmetError(AssertionError):
    pass


class SyncClaimCacheUnmetError(AssertionError):
    pass


@runtime_checkable
class OutageError(Protocol):
    outage: bool


def standin_outage(message: str) -> SyncPointUnreachableError:
    error = SyncPointUnreachableError(message)
    if isinstance(error, OutageError):
        error.outage = True
    return error


class StandInClaims(InMemoryClaims):
    reachable = True

    @override
    async def take(self, job: str, holder: str) -> Claim:
        if not self.reachable:
            message = "rehearsal clone is offline; shared-store stand-in unreachable"
            raise standin_outage(message)
        return await super().take(job, holder)

    @override
    async def release(self, claim: Claim) -> bool:
        if not self.reachable:
            message = "rehearsal clone is offline"
            raise standin_outage(message)
        return await super().release(claim)

    @override
    async def list(self) -> builtins.list[Claim]:
        if not self.reachable:
            message = "rehearsal clone is offline"
            raise standin_outage(message)
        return await super().list()

    @override
    async def take_over(self, observed: Claim, holder: str) -> Claim | None:
        if not self.reachable:
            message = "rehearsal clone is offline"
            raise standin_outage(message)
        return await super().take_over(observed, holder)


def claims_for(vault: Path, store: ClaimStore) -> Claims:
    factory: Callable[[Path], Claims] | None = getattr(claims_module, "GitClaims", None)
    return factory(vault) if factory is not None else StandInClaims(store)


def head(c: Components) -> str:
    return git(c.layout.vault_root, "rev-parse", "HEAD").strip()


def update(c: Components, fields: dict[str, object], ref: str = "org/1") -> str:
    before = head(c)
    version = run(c.entity_router.read(ref=ref)).meta.version
    _ = run(c.entity_router.update(ref=ref, version=version, fields=fields))
    after = head(c)
    assert before != after, "router write did not commit"
    assert git(c.layout.vault_root, "status", "--porcelain") == ""
    return after


def documents(c: Components, kind: str) -> list[frontmatter_io.Document]:
    return [
        doc
        for path in c.layout.vault_root.rglob("*.md")
        if ".git" not in path.parts and ".a2kay" not in path.parts
        if (doc := frontmatter_io.read(path)).frontmatter.get("type") == kind
    ]


def meta(name: str = "rehearsal-job", provider: str = "claude-code-cli") -> JobMeta:
    return JobMeta(name=name, needs=("llm",), llm_provider=provider)


async def execute(c: Components, name: str, fields: dict[str, object], *, created: str | None = None) -> JobRunResult:
    before = head(c)
    with as_job(name):
        record = await c.entity_router.read(ref="org/1")
        _ = await c.entity_router.update(ref="org/1", version=record.meta.version, fields=fields)
        if created is not None:
            _ = await c.entity_router.create(type_="note", id_=created, title=created, body="Local job follow-up.\n")
    assert head(c) != before
    messages = git(c.layout.vault_root, "log", f"{before}..HEAD", "--format=%B")
    assert f"A2kay-Principal: job:{name}" in messages
    runs = [line for line in messages.splitlines() if line.startswith("A2kay-Job-Run:")]
    assert len(runs) == (2 if created else 1)
    assert len(set(runs)) == 1, "one fake job must use the real job context's single run id"
    return JobRunResult(name=name, status="success", duration_ms=0)


@dataclass
class Rig:
    left: Components
    right: Components
    remote: Path
    base: str

    def sync(self, c: Components) -> HistorySyncResult:
        return run(c.admin_router.sync())

    def offline(self, c: Components) -> None:
        git(c.layout.vault_root, "remote", "set-url", "origin", str(self.remote.parent / "unreachable.git"))
        claims = c.admin_router.job_flow._claims
        if isinstance(claims, StandInClaims):
            claims.reachable = False
        assert git(self.remote, "rev-parse", "main").strip()
        other = self.right if c is self.left else self.left
        assert git(other.layout.vault_root, "remote", "get-url", "origin").strip() == str(self.remote)
        assert self.sync(c).state == "offline"

    def reconnect(self, c: Components) -> None:
        git(c.layout.vault_root, "remote", "set-url", "origin", str(self.remote))
        claims = c.admin_router.job_flow._claims
        if isinstance(claims, StandInClaims):
            claims.reachable = True

    def diverged(self) -> None:
        left, right = head(self.left), head(self.right)
        assert left != right
        assert self.base not in {left, right}
        git(self.left.layout.vault_root, "fetch", "-q", str(self.right.layout.vault_root), "main")
        common = git(self.left.layout.vault_root, "merge-base", left, right).strip()
        assert common == self.base, "both real router histories must diverge from the seed"

    def converge(self) -> None:
        before = head(self.left), head(self.right)
        reports = [self.sync(self.left), self.sync(self.right), self.sync(self.left)]
        assert all(report.state in {"ok", "conflict"} for report in reports), reports
        if any(report.state != "ok" for report in reports):
            detail = [(r.state, r.merge, r.conflicted) for r in reports]
            for c, sha in zip((self.left, self.right), before, strict=True):
                git(c.layout.vault_root, "merge-base", "--is-ancestor", sha, "HEAD")
                if c.admin_router.history_sync.lock.locked():
                    with pytest.raises(VaultLockedError):
                        run(c.entity_router.read(ref="org/1"))
                    with pytest.raises(VaultLockedError):
                        run(c.entity_router.create(type_="note", id_="locked-probe", title="Locked probe"))
            message = f"sync did not converge: {detail}; both original commits remain; merge locks reads/writes"
            raise MergeRuleUnmetError(message)
        assert head(self.left) == head(self.right) == git(self.remote, "rev-parse", "main").strip()
        for c in (self.left, self.right):
            assert not c.admin_router.history_sync.lock.locked()

    def fields(self, c: Components) -> dict[str, object]:
        return run(c.entity_router.read(ref="org/1")).fields


def person_update(c: Components, fields: dict[str, object], person: str) -> None:
    with as_job(Call(principal=f"mcp:{person}")):
        update(c, fields)
    trailers = git(c.layout.vault_root, "show", "-s", "--format=%(trailers:only,unfold)", "HEAD")
    assert f"A2kay-Principal: mcp:{person}" in trailers
    assert "A2kay-Job-Run:" not in trailers
