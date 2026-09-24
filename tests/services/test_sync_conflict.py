"""sync conflict handling — ours/theirs node resolution + resume (a2kay-sync).

A pull conflict is left in progress and reported by node identity with git's clean
ours/theirs versions (never the marker-corrupted file, so frontmatter conflicts work
too). Resolving the entity and re-running completes the merge.
"""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

import git_porcelain
import pytest

from a2kay.core.schema import EntityType
from a2kay.core.typed_errors import SyncConflictError
from a2kay.services import sync

if TYPE_CHECKING:
    from collections.abc import Sequence

pytestmark = pytest.mark.git


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _init(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "t@example.com")
    _git(path, "config", "user.name", "T")


async def _noop_reconcile() -> Any:
    return {"ok": True}


class _Guard:
    async def __aenter__(self) -> _Guard:
        return self

    async def __aexit__(self, *a: object) -> None:
        return None


def _note_schema() -> EntityType:
    """The real type, not a one-attribute shape: `synchronize` reads `placement`, which
    an object carrying a bare `file_pattern` string does not have."""
    return EntityType(name="note", file_pattern="Notes/{id}.md", when_to_use="x")


class _Node:
    def __init__(self, rel: str) -> None:
        # id is the filename stem; uri synthetic.
        self.path = rel
        self.type = "note"
        self.id = Path(rel).stem
        self.uri = f"kay://entity/note/{self.id}"


class _Graph:
    def __init__(self, rels: list[str]) -> None:
        self._nodes = [_Node(r) for r in rels]

    def nodes_at_paths(self, rels: Sequence[str]) -> list[_Node]:
        return [n for n in self._nodes if n.path in rels]


def _conflicting_clones(tmp_path: Path, rel: str, base: str, ours: str, theirs: str) -> Path:
    """Build origin with `base`, then two clones that edit `rel` divergently; push
    'theirs' to origin and leave 'ours' uncommitted-pulled in `work`."""
    origin = tmp_path / "o.git"
    origin.mkdir()
    _git(origin, "init", "-q", "--bare", "-b", "main")
    seed = tmp_path / "seed"
    _init(seed)
    (seed / "Notes").mkdir()
    (seed / rel).write_text(base, encoding="utf-8")
    _git(seed, "add", "-A")
    _git(seed, "commit", "-qm", "base")
    _git(seed, "remote", "add", "origin", str(origin))
    _git(seed, "push", "-q", "-u", "origin", "main")

    # 'theirs' lands on origin via a second clone.
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(origin), str(other))
    _git(other, "config", "user.email", "o@e.com")
    _git(other, "config", "user.name", "O")
    (other / rel).write_text(theirs, encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "theirs")
    _git(other, "push", "-q")

    # 'work' commits 'ours' locally (diverged from origin).
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(origin) + "", str(work))
    # work was cloned BEFORE theirs? No — clone after, so reset work to base first.
    _git(work, "config", "user.email", "w@e.com")
    _git(work, "config", "user.name", "W")
    _git(work, "reset", "-q", "--hard", "HEAD~1")  # back to base, before theirs
    (work / rel).write_text(ours, encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "ours")
    return work


def test_body_conflict_reports_node_with_ours_theirs(tmp_path: Path) -> None:
    rel = "Notes/idea.md"
    work = _conflicting_clones(
        tmp_path,
        rel,
        base="---\ntype: note\n---\nbase\n",
        ours="---\ntype: note\n---\nOURS body\n",
        theirs="---\ntype: note\n---\nTHEIRS body\n",
    )
    graph = _Graph([rel])
    with pytest.raises(SyncConflictError) as ei:
        asyncio.run(
            sync.synchronize(
                work, mode="full", schemas={"note": _note_schema()}, graph=graph, reconcile=_noop_reconcile, write_guard=_Guard()
            )
        )
    nodes = ei.value.details["conflicted_nodes"]
    assert any(n["id"] == "idea" and "OURS body" in n["ours"] and "THEIRS body" in n["theirs"] for n in nodes)
    # No push happened (still mid-merge).
    assert git_porcelain.merge_in_progress(work) is True


def test_frontmatter_conflict_still_yields_clean_versions(tmp_path: Path) -> None:
    rel = "Notes/p.md"
    work = _conflicting_clones(
        tmp_path,
        rel,
        base="---\ntype: note\nstatus: new\n---\nb\n",
        ours="---\ntype: note\nstatus: ours\n---\nb\n",
        theirs="---\ntype: note\nstatus: theirs\n---\nb\n",
    )
    graph = _Graph([rel])
    with pytest.raises(SyncConflictError) as ei:
        asyncio.run(
            sync.synchronize(
                work, mode="full", schemas={"note": _note_schema()}, graph=graph, reconcile=_noop_reconcile, write_guard=_Guard()
            )
        )
    nodes = ei.value.details["conflicted_nodes"]
    # ours/theirs are the clean stage blobs (parseable), even though the working file has markers.
    assert any("status: ours" in n["ours"] and "status: theirs" in n["theirs"] for n in nodes)


def test_resolving_then_resyncing_completes_the_merge(tmp_path: Path) -> None:
    rel = "Notes/idea.md"
    work = _conflicting_clones(
        tmp_path, rel, base="---\ntype: note\n---\nbase\n", ours="---\ntype: note\n---\nOURS\n", theirs="---\ntype: note\n---\nTHEIRS\n"
    )
    graph = _Graph([rel])
    schemas = {"note": _note_schema()}
    with pytest.raises(SyncConflictError):
        asyncio.run(sync.synchronize(work, mode="full", schemas=schemas, graph=graph, reconcile=_noop_reconcile, write_guard=_Guard()))
    # Resolve the node (drop markers) the way entity.update would.
    (work / rel).write_text("---\ntype: note\n---\nMERGED\n", encoding="utf-8")
    out = asyncio.run(sync.synchronize(work, mode="full", schemas=schemas, graph=graph, reconcile=_noop_reconcile, write_guard=_Guard()))
    assert out.pushed is True
    assert git_porcelain.merge_in_progress(work) is False


def test_unresolved_conflict_stays_paused(tmp_path: Path) -> None:
    rel = "Notes/idea.md"
    work = _conflicting_clones(
        tmp_path, rel, base="---\ntype: note\n---\nbase\n", ours="---\ntype: note\n---\nOURS\n", theirs="---\ntype: note\n---\nTHEIRS\n"
    )
    graph = _Graph([rel])
    schemas = {"note": _note_schema()}
    with pytest.raises(SyncConflictError):
        asyncio.run(sync.synchronize(work, mode="full", schemas=schemas, graph=graph, reconcile=_noop_reconcile, write_guard=_Guard()))
    # Markers still present → a second sync re-reports, does not push.
    with pytest.raises(SyncConflictError):
        asyncio.run(sync.synchronize(work, mode="full", schemas=schemas, graph=graph, reconcile=_noop_reconcile, write_guard=_Guard()))
    assert git_porcelain.merge_in_progress(work) is True
