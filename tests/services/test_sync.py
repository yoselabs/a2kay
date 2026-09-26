"""sync service — fail-loud git wrapper + synchronize orchestration (a2kay-sync).

Exercised against REAL temp git repos + a bare remote (higher fidelity than
mocking subprocess; git is present in CI).
"""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any, override

import git_porcelain
import pytest

from a2kay.core.typed_errors import SyncValidationError
from a2kay.services import sync
from a2kay.services.validation import GateViolation

if TYPE_CHECKING:
    from collections.abc import Sequence

pytestmark = pytest.mark.git


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "t@example.com")
    _git(path, "config", "user.name", "Tester")


def _clone_with_remote(tmp_path: Path) -> tuple[Path, Path]:
    """A bare remote + a working clone wired to it, with one initial commit."""
    origin = tmp_path / "origin.git"
    origin.mkdir()
    _git(origin, "init", "-q", "--bare", "-b", "main")
    work = tmp_path / "work"
    _init_repo(work)
    (work / "seed.md").write_text("seed\n", encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "seed")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "-u", "origin", "main")
    return work, origin


async def _noop_reconcile() -> Any:
    return {"reconciled": True}


class _FakeGuard:
    async def __aenter__(self) -> _FakeGuard:
        return self

    async def __aexit__(self, *a: object) -> None:
        return None


def test_run_git_fails_loud_on_nonzero(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    # sync.run_git is the re-exported git_porcelain function → it raises the package's GitError.
    with pytest.raises(git_porcelain.GitError):
        sync.run_git(tmp_path, "rev-parse", "--verify", "does-not-exist")


def test_is_repo_and_not_a_repo(tmp_path: Path) -> None:
    assert sync.is_repo(tmp_path) is False
    _init_repo(tmp_path)
    assert sync.is_repo(tmp_path) is True


def test_current_mode_defaults_off(monkeypatch: Any) -> None:
    monkeypatch.delenv("A2KAY_SYNC_MODE", raising=False)
    assert sync.current_mode() == "off"
    monkeypatch.setenv("A2KAY_SYNC_MODE", "full")
    assert sync.current_mode() == "full"
    monkeypatch.setenv("A2KAY_SYNC_MODE", "bogus")
    assert sync.current_mode() == "off"


def test_sync_status_clean_and_dirty(tmp_path: Path) -> None:
    work, _ = _clone_with_remote(tmp_path)
    assert sync.sync_status(work)["clean"] is True
    (work / "new.md").write_text("x\n", encoding="utf-8")
    st = sync.sync_status(work)
    assert st["clean"] is False
    assert st["changed_files"] >= 1


def test_sync_status_behind(tmp_path: Path) -> None:
    work, origin = _clone_with_remote(tmp_path)
    # A second clone advances origin.
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(origin), str(other))
    _git(other, "config", "user.email", "o@example.com")
    _git(other, "config", "user.name", "Other")
    (other / "remote.md").write_text("from other\n", encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "advance")
    _git(other, "push", "-q")
    sync.run_git(work, "fetch", "-q")
    assert sync.sync_status(work)["behind"] >= 1


def test_readiness_reports_missing_identity(tmp_path: Path, monkeypatch: Any) -> None:
    # Isolate from the machine's global/system git identity so "missing" is real.
    empty = tmp_path / "empty-gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(empty))
    repo = tmp_path / "repo"
    repo.mkdir()
    sync.run_git(repo, "init", "-q", "-b", "main")
    r = sync.readiness(repo)
    assert r["is_repo"] is True
    assert r["identity"] is False


def test_off_mode_is_a_noop(tmp_path: Path) -> None:

    work, _ = _clone_with_remote(tmp_path)
    (work / "dirty.md").write_text("y\n", encoding="utf-8")
    out = asyncio.run(
        sync.synchronize(work, mode="off", schemas={}, graph=_StubGraph(), reconcile=_noop_reconcile, write_guard=_FakeGuard())
    )
    assert out.disabled is True
    assert out.committed is False


def test_full_sync_commits_pulls_pushes(tmp_path: Path) -> None:

    work, origin = _clone_with_remote(tmp_path)
    (work / "Notes").mkdir()
    (work / "Notes" / "idea.md").write_text("idea\n", encoding="utf-8")
    out = asyncio.run(
        sync.synchronize(
            work, mode="full", schemas={}, graph=_StubGraph(), reconcile=_noop_reconcile, write_guard=_FakeGuard(), message="add idea"
        )
    )
    assert out.committed is True
    assert out.pushed is True
    # The commit reached origin.
    log = _git(origin, "log", "--oneline")
    assert "add idea" in log


def test_pull_only_never_pushes(tmp_path: Path) -> None:

    work, origin = _clone_with_remote(tmp_path)
    (work / "local.md").write_text("local\n", encoding="utf-8")
    before = _git(origin, "rev-parse", "HEAD")
    out = asyncio.run(
        sync.synchronize(work, mode="pull-only", schemas={}, graph=_StubGraph(), reconcile=_noop_reconcile, write_guard=_FakeGuard())
    )
    assert out.committed is False
    assert out.pushed is False
    assert _git(origin, "rev-parse", "HEAD") == before  # origin untouched


class _StubGraph:
    def nodes_at_paths(self, rels: Sequence[str]) -> list[Any]:
        return []


class _NodeStub:
    """A minimal graph node whose ``path`` lets ``paths_to_nodes`` resolve it as an entity."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.type = "note"
        self.id = Path(path).stem
        self.uri = f"kay://entity/note/{self.id}"


class _GraphWithNode:
    def __init__(self, *paths: str) -> None:
        self._nodes = [_NodeStub(p) for p in paths]

    def nodes_at_paths(self, rels: Sequence[str]) -> list[Any]:
        return [n for n in self._nodes if n.path in rels]


# --- sync-gate (two-gate-validation) ------------------------------------------


def test_full_sync_with_new_violation_raises_and_commits_nothing(tmp_path: Path) -> None:
    work, origin = _clone_with_remote(tmp_path)
    (work / "Notes").mkdir()
    (work / "Notes" / "bad.md").write_text("bad\n", encoding="utf-8")
    head_before = _git(work, "rev-parse", "HEAD")
    origin_before = _git(origin, "rev-parse", "HEAD")

    def gate(paths: list[str]) -> list[GateViolation]:
        return [GateViolation(path=paths[0], check="required_field")] if paths else []

    try:
        asyncio.run(
            sync.synchronize(
                work,
                mode="full",
                schemas={},
                graph=_GraphWithNode("Notes/bad.md"),
                reconcile=_noop_reconcile,
                write_guard=_FakeGuard(),
                gate=gate,
            )
        )
        msg = "expected SyncValidationError"
        raise AssertionError(msg)
    except SyncValidationError as exc:
        assert exc.details["violations"] == [{"path": "Notes/bad.md", "check": "required_field"}]

    # NO commit: HEAD unchanged, tree still dirty, origin untouched.
    assert _git(work, "rev-parse", "HEAD") == head_before
    assert sync.sync_status(work)["clean"] is False
    assert _git(origin, "rev-parse", "HEAD") == origin_before


def test_full_sync_with_empty_gate_commits_as_before(tmp_path: Path) -> None:
    work, origin = _clone_with_remote(tmp_path)
    (work / "Notes").mkdir()
    (work / "Notes" / "good.md").write_text("good\n", encoding="utf-8")
    called: list[list[str]] = []

    def gate(paths: list[str]) -> list[GateViolation]:
        called.append(paths)
        return []

    out = asyncio.run(
        sync.synchronize(
            work,
            mode="full",
            schemas={},
            graph=_GraphWithNode("Notes/good.md"),
            reconcile=_noop_reconcile,
            write_guard=_FakeGuard(),
            gate=gate,
            message="add good",
        )
    )
    assert out.committed is True
    assert out.pushed is True
    assert called == [["Notes/good.md"]]  # the gate ran over the dirty entity paths
    assert "add good" in _git(origin, "log", "--oneline")


def test_gate_not_called_in_pull_only_mode(tmp_path: Path) -> None:
    work, _ = _clone_with_remote(tmp_path)
    (work / "local.md").write_text("local\n", encoding="utf-8")
    called: bool = False  # annotated: a `nonlocal` write from the callback below is invisible to the checker

    def gate(paths: list[str]) -> list[GateViolation]:
        nonlocal called
        called = True
        return []

    asyncio.run(
        sync.synchronize(
            work, mode="pull-only", schemas={}, graph=_StubGraph(), reconcile=_noop_reconcile, write_guard=_FakeGuard(), gate=gate
        )
    )
    assert called is False


def test_gate_not_called_in_off_mode(tmp_path: Path) -> None:
    work, _ = _clone_with_remote(tmp_path)
    (work / "dirty.md").write_text("y\n", encoding="utf-8")
    called: bool = False  # annotated: a `nonlocal` write from the callback below is invisible to the checker

    def gate(paths: list[str]) -> list[GateViolation]:
        nonlocal called
        called = True
        return []

    asyncio.run(
        sync.synchronize(work, mode="off", schemas={}, graph=_StubGraph(), reconcile=_noop_reconcile, write_guard=_FakeGuard(), gate=gate)
    )
    assert called is False


def test_gate_not_called_in_dry_run(tmp_path: Path) -> None:
    work, _ = _clone_with_remote(tmp_path)
    (work / "Notes").mkdir()
    (work / "Notes" / "x.md").write_text("x\n", encoding="utf-8")
    called: bool = False  # annotated: a `nonlocal` write from the callback below is invisible to the checker

    def gate(paths: list[str]) -> list[GateViolation]:
        nonlocal called
        called = True
        return []

    out = asyncio.run(
        sync.synchronize(
            work,
            mode="full",
            schemas={},
            graph=_StubGraph(),
            reconcile=_noop_reconcile,
            write_guard=_FakeGuard(),
            gate=gate,
            dry_run=True,
        )
    )
    assert called is False
    assert out.committed is False


def test_push_retry_absorbs_a_diverged_remote(tmp_path: Path) -> None:
    # work and origin diverge on different files (no conflict). A first push would be
    # rejected non-ff; _push_with_retry re-pulls (merges) and re-pushes to success.
    work, origin = _clone_with_remote(tmp_path)
    other = tmp_path / "other2"
    _git(tmp_path, "clone", "-q", str(origin), str(other))
    _git(other, "config", "user.email", "o@e.com")
    _git(other, "config", "user.name", "O")
    (other / "theirs.md").write_text("theirs\n", encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "theirs")
    _git(other, "push", "-q")
    # work commits its own file locally (now diverged: ahead + behind).
    (work / "ours.md").write_text("ours\n", encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "ours")

    sync._push_with_retry(work, {}, _StubGraph())

    log = _git(origin, "log", "--oneline")
    assert "ours" in log and "theirs" in log


class _CountingGraph(_GraphWithNode):
    def __init__(self, *paths: str) -> None:
        super().__init__(*paths)
        self.lookups = 0

    @override
    def nodes_at_paths(self, rels: Sequence[str]) -> list[Any]:
        self.lookups += 1
        return super().nodes_at_paths(rels)


def test_many_paths_cost_one_graph_lookup() -> None:
    """Resolving N paths is one graph query, not a scan of every node per path."""
    graph = _CountingGraph("Notes/a.md", "Notes/b.md")
    got = sync.paths_to_nodes(Path("/nonexistent"), ["Notes/a.md", "Notes/b.md", "loose.txt"], {}, graph)
    assert graph.lookups == 1
    assert got["Notes/a.md"] == {"type": "note", "id": "a", "uri": "kay://entity/note/a"}
    assert got["loose.txt"] is None


def test_an_unindexed_padded_path_names_the_canonical_entity() -> None:
    """A dirty file the graph has not indexed yet gets the same identity the indexer
    would give it: `Projects/085-acme` is project 85 (ADR 0032), not project 085."""
    from a2kay.core.schema import EntityType  # noqa: PLC0415 — only this test builds a schema

    schemas = {"project": EntityType(name="project", file_pattern="Projects/{id}-{slug}/README.md")}
    got = sync.paths_to_nodes(Path("/nonexistent"), ["Projects/085-acme/README.md"], schemas, _StubGraph())
    assert got["Projects/085-acme/README.md"] == {"type": "project", "id": "85", "uri": "kay://entity/project/85"}


def test_an_unindexed_file_on_disk_is_named_by_its_frontmatter_too(tmp_path: Path) -> None:
    """Sync reads the file the graph has not seen, so a slug-named entity whose id lives
    in frontmatter gets the id the indexer would give it — not its slug (ADR 0036)."""
    from a2kay.core.schema import EntityType  # noqa: PLC0415 — only these tests build a schema

    (tmp_path / "Notes").mkdir()
    (tmp_path / "Notes" / "price-ideas.md").write_text("---\ntype: note\nid: pricing-ideas\n---\n")
    schemas = {"note": EntityType(name="note", file_pattern="Notes/{slug}.md")}
    got = sync.paths_to_nodes(tmp_path, ["Notes/price-ideas.md", "Notes/gone.md"], schemas, _StubGraph())
    assert got["Notes/price-ideas.md"] == {"type": "note", "id": "pricing-ideas", "uri": "kay://entity/note/pricing-ideas"}
    assert got["Notes/gone.md"] == {"type": "note", "id": "gone", "uri": "kay://entity/note/gone"}
