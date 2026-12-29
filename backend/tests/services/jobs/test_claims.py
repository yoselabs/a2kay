from __future__ import annotations

import asyncio
import json
import socket
from threading import Lock, get_ident
from typing import TYPE_CHECKING

import git_porcelain as git
import pytest
from git_porcelain.testing import git as run_git

from a2kay.services.jobs.claims import Claim, ClaimStore, GitClaims, InMemoryClaims, SyncPointUnreachableError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


@pytest.fixture
def claim_clones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    monkeypatch.delenv("A2KAY_HISTORY_REMOTE", raising=False)
    remote = tmp_path / "remote.git"
    run_git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    one, two = tmp_path / "one", tmp_path / "two"
    run_git(tmp_path, "clone", str(remote), str(one))
    run_git(one, "commit", "--allow-empty", "-m", "seed")
    run_git(one, "push", "-u", "origin", "main")
    run_git(tmp_path, "clone", str(remote), str(two))
    return one, two


@pytest.mark.parametrize("operation", ["take", "retake", "release", "stale-release", "stale-takeover", "list"])
def test_git_claims_fence_two_clones(claim_clones: tuple[Path, Path], operation: str) -> None:
    one, two = claim_clones
    before = run_git(one, "rev-parse", "HEAD")
    note = one / "note.md"
    note.write_text("staged\n", encoding="utf-8")
    run_git(one, "add", "note.md")
    note.write_text("unstaged\n", encoding="utf-8")
    status = run_git(one, "status", "--porcelain")
    index = run_git(one, "diff", "--cached")
    refs = [run_git(path, "show-ref") for path in (one, two)]
    fetch_heads = [path / ".git" / "FETCH_HEAD" for path in (one, two)]
    fetched = [path.read_bytes() if path.exists() else None for path in fetch_heads]

    async def go() -> None:
        first, second = GitClaims(one), GitClaims(two)
        original = await first.take("read-the-call", "harbor")
        assert len(original.token) == 40
        assert run_git(one, "show", "-s", "--format=%P", original.token).strip() == ""
        assert run_git(one, "ls-tree", original.token) == ""
        message = json.loads(run_git(one, "show", "-s", "--format=%B", original.token))
        assert message["job"] == original.job
        assert message["holder"] == original.holder
        assert message["nonce"]
        if operation == "take":
            assert await second.take(original.job, "island") == original
        elif operation == "retake":
            renewed = await second.take(original.job, original.holder)
            assert renewed.token != original.token
            assert await first.list() == [renewed]
        elif operation == "release":
            assert await second.release(original)
            assert await first.list() == []
        elif operation == "stale-release":
            replacement = await second.take_over(original, "island")
            assert replacement is not None
            assert replacement.token != original.token
            assert not await first.release(original)
            assert await first.list() == [replacement]
        elif operation == "stale-takeover":
            renewed = await first.take(original.job, original.holder)
            assert await second.take_over(original, "island") is None
            assert await second.list() == [renewed]
        else:
            other = await second.take("file-asks", "island")
            assert sorted(await first.list(), key=lambda claim: claim.job) == [other, original]

    asyncio.run(go())
    assert run_git(one, "rev-parse", "HEAD") == before
    assert run_git(two, "rev-parse", "HEAD") == before
    assert run_git(one, "status", "--porcelain") == status
    assert run_git(one, "diff", "--cached") == index
    assert note.read_text(encoding="utf-8") == "unstaged\n"
    assert run_git(two, "status", "--porcelain") == ""
    assert [run_git(path, "show-ref") for path in (one, two)] == refs
    assert [path.read_bytes() if path.exists() else None for path in fetch_heads] == fetched
    assert run_git(one, "ls-remote", "origin", "refs/heads/main").split()[0] == before.strip()


@pytest.mark.parametrize("operation", ["take", "release", "take_over", "list"])
def test_git_claims_report_unreachable_remote(claim_clones: tuple[Path, Path], operation: str) -> None:
    one, _ = claim_clones

    async def go() -> None:
        claims = GitClaims(one)
        original = await claims.take("file-asks", "harbor")
        run_git(one, "remote", "set-url", "origin", str(one.parent / "missing.git"))
        if operation == "take":
            request = claims.take(original.job, "island")
        elif operation == "release":
            request = claims.release(original)
        elif operation == "take_over":
            request = claims.take_over(original, "island")
        else:
            request = claims.list()
        with pytest.raises(SyncPointUnreachableError) as caught:
            await request
        assert caught.value.outage

    asyncio.run(go())


@pytest.mark.parametrize("operation", ["take", "release", "take_over", "list"])
def test_git_claims_network_failure_is_an_outage(claim_clones: tuple[Path, Path], operation: str) -> None:
    one, _ = claim_clones

    async def go(url: str) -> None:
        claims = GitClaims(one)
        original = await claims.take("file-asks", "harbor")
        run_git(one, "remote", "set-url", "origin", url)
        if operation == "take":
            request = claims.take(original.job, "island")
        elif operation == "release":
            request = claims.release(original)
        elif operation == "take_over":
            request = claims.take_over(original, "island")
        else:
            request = claims.list()
        with pytest.raises(SyncPointUnreachableError) as caught:
            await request
        assert caught.value.outage

    with socket.socket() as unreachable:
        unreachable.bind(("127.0.0.1", 0))
        asyncio.run(go(f"git://127.0.0.1:{unreachable.getsockname()[1]}/vault.git"))


@pytest.mark.parametrize("mode", ["no-repo", "no-remote", "no-upstream"])
def test_git_claims_without_sync_point_stay_local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    monkeypatch.delenv("A2KAY_HISTORY_REMOTE", raising=False)
    if mode != "no-repo":
        run_git(tmp_path, "init", "-b", "main")
    if mode == "no-upstream":
        run_git(tmp_path, "remote", "add", "origin", str(tmp_path / "missing.git"))

    async def go() -> None:
        claims = GitClaims(tmp_path)
        claim = await claims.take("file-asks", "harbor")
        assert claim.holder == "harbor"
        assert await claims.list() == [claim]
        assert await claims.release(claim)
        assert await claims.list() == []

    asyncio.run(go())


@pytest.mark.parametrize("failure", ["timeout", "offline", "auth", "corrupt", "lock"])
def test_git_claim_transport_errors_are_unreachable(claim_clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    def unreachable(*args: object, **kwargs: object) -> tuple[git.RefOutcome, ...]:
        if failure == "timeout":
            msg = "git timed out"
            raise git.GitTimeout(msg, retryable=True)
        if failure == "corrupt":
            msg = "fatal: corrupt claim object"
            raise git.GitError(msg)
        if failure == "lock":
            msg = "timed out waiting for a lock"
            raise TimeoutError(msg)
        msg = "Permission denied (publickey)." if failure == "auth" else "Connection refused"
        raise git.RemoteError(msg, reason="auth" if failure == "auth" else "offline")

    monkeypatch.setattr(git, "push_refs", unreachable)
    with pytest.raises(SyncPointUnreachableError) as caught:
        asyncio.run(GitClaims(claim_clones[0]).take("file-asks", "harbor"))
    assert caught.value.outage == (failure in {"timeout", "offline"})


@pytest.mark.parametrize("message", ["Connection timed out", '{"job":"other","holder":"harbor","nonce":"demo"}'])
def test_invalid_claim_data_is_not_an_outage(claim_clones: tuple[Path, Path], message: str) -> None:
    one, _ = claim_clones
    run_git(one, "commit", "--allow-empty", "-m", message)
    token = run_git(one, "rev-parse", "HEAD").strip()
    run_git(one, "push", "origin", f"{token}:refs/a2kay/claims/file-asks")
    with pytest.raises(SyncPointUnreachableError, match=r"invalid claim|disagrees") as caught:
        asyncio.run(GitClaims(one).take("file-asks", "island"))
    assert not caught.value.outage


def test_remote_off_never_pushes_a_claim(claim_clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    one, _ = claim_clones
    monkeypatch.setenv("A2KAY_HISTORY_REMOTE", "off")
    claim = asyncio.run(GitClaims(one).take("file-asks", "harbor"))
    assert claim.holder == "harbor"
    assert run_git(one, "ls-remote", "origin", "refs/a2kay/claims/*") == ""


def test_claim_uses_the_branch_upstream_remote(claim_clones: tuple[Path, Path]) -> None:
    one, two = claim_clones
    run_git(one, "remote", "rename", "origin", "vault")
    original = asyncio.run(GitClaims(one).take("file-asks", "harbor"))
    assert asyncio.run(GitClaims(two).take(original.job, "island")) == original


def test_claim_push_runs_in_a_worker_with_a_short_timeout(claim_clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    main_thread = get_ident()
    lock = Lock()
    push = git.push_refs
    calls: list[float] = []

    def bounded_push(
        repo: Path, remote: str, edits: Sequence[git.PushEdit], *, ambient: Mapping[str, str], timeout: float = 120
    ) -> tuple[git.RefOutcome, ...]:
        assert get_ident() != main_thread
        assert lock.locked()
        calls.append(timeout)
        return push(repo, remote, edits, ambient=ambient, timeout=timeout)

    monkeypatch.setattr(git, "push_refs", bounded_push)
    asyncio.run(GitClaims(claim_clones[0], lock=lock).take("file-asks", "harbor"))
    assert calls == [15.0]


@pytest.mark.parametrize("phase", ["create", "renew"])
def test_refused_take_reports_the_racing_holder(claim_clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, phase: str) -> None:
    one, two = claim_clones
    first, second = GitClaims(one), GitClaims(two)
    observed = asyncio.run(first.take("file-asks", "harbor")) if phase == "renew" else None
    raced: list[Claim] = []
    push = git.push_refs

    def racing_push(
        repo: Path, remote: str, edits: Sequence[git.PushEdit], *, ambient: Mapping[str, str], timeout: float = 120
    ) -> tuple[git.RefOutcome, ...]:
        edit = edits[0]
        if repo == one and not raced and isinstance(edit, git.RefLease) and (phase == "create" or edit.expected is not None):
            rival = (
                asyncio.run(second.take_over(observed, "island"))
                if observed is not None
                else asyncio.run(second.take("file-asks", "island"))
            )
            assert rival is not None
            raced.append(rival)
        return push(repo, remote, edits, ambient=ambient, timeout=timeout)

    monkeypatch.setattr(git, "push_refs", racing_push)
    result = asyncio.run(first.take("file-asks", "harbor"))
    assert raced == [result]
    assert result.holder == "island"


def test_tokens_fence_release_and_takeover_and_allow_the_holder_to_retry() -> None:
    async def go() -> None:
        store = ClaimStore()
        first, second = InMemoryClaims(store), InMemoryClaims(store)
        original = await first.take("read-the-call", "harbor")
        assert await second.take("read-the-call", "island") == original
        renewed = await first.take("read-the-call", "harbor")
        assert renewed.token != original.token
        assert not await second.take_over(original, "island")
        assert not await first.release(original)
        replacement = await second.take_over(renewed, "island")
        assert replacement is not None
        assert replacement.token != renewed.token
        assert not await first.release(renewed)
        assert await second.list() == [replacement]
        assert await second.release(replacement)
        assert await first.list() == []

    asyncio.run(go())
