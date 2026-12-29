from __future__ import annotations

import os
from dataclasses import replace
from typing import TYPE_CHECKING

import git_porcelain as git
from atomic_io import atomic_write_text
from git_porcelain.history import log_range
from git_porcelain.tree_merge import MergePath, advance_merge, commit_merge, merge_tree

from a2kay.core.writes.read_only import SYNC_PRINCIPAL
from a2kay.services.history.commits import COMMITTER, SERVER_COMMIT_CONFIG
from a2kay.services.history.side_history import read_sides
from a2kay.services.history.sync import records, snapshots
from a2kay.services.history.sync.notices import preserve
from a2kay.services.history.sync.support import sync_identity

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from git_porcelain.tree_merge import TreeMerge


def merge(vault: Path, upstream: str) -> git.MergeResult:
    if git.status(vault, ambient=os.environ):
        return git.MergeResult("blocked", error="record sync requires a clean index and working tree")
    merged = merge_tree(vault, "HEAD", upstream, ambient=os.environ)
    try:
        return _resolve(vault, merged)
    except records.OwnerRequiredError as exc:
        return _owner_result(vault, tuple(merged.paths), str(exc))
    except ValueError as exc:
        return git.MergeResult("blocked", error=str(exc))


def _owner_result(vault: Path, paths: tuple[str, ...], reason: str) -> git.MergeResult:
    directory = git.git_dir(vault)
    if directory is None:
        raise records.OwnerRequiredError(reason)
    atomic_write_text(directory / "record-merge-owner", reason)
    return git.MergeResult("conflict", conflicted=paths, error=reason)


def _resolve(vault: Path, merged: TreeMerge) -> git.MergeResult:
    base, published, late = [snapshots.snapshot(vault, revision, os.environ) for revision in (merged.base, merged.theirs, merged.ours)]
    protected = tuple(
        path
        for path in base.keys() | published.keys() | late.keys()
        if path.startswith((".a2kay/", "ontology/"))
        and published.get(path) != late.get(path)
        and base.get(path) not in {published.get(path), late.get(path)}
    )
    if protected:
        return _owner_result(vault, protected, f"owner must reconcile settings on both sides: {', '.join(sorted(protected))}")
    for revision in (merged.base, merged.theirs, merged.ours):
        tree = git.RealRepo(vault, ambient=os.environ).tree(revision)
        if tree is None or any(mode != "100644" for mode, _blob in tree.files.values()):
            msg = "owner must reconcile file modes: record resolutions carry regular non-executable files only"
            raise records.OwnerRequiredError(msg)
    schemas = snapshots.ontology(snapshots.snapshot(vault, merged.tree, os.environ)).schemas
    record_paths = {
        path for files in (base, published, late) for path, data in files.items() if snapshots.identity(path, data, schemas) is not None
    }
    histories = [log_range(vault, merged.base, tip, ambient=os.environ) for tip in (merged.theirs, merged.ours)]
    published_sides, late_sides = [
        read_sides(vault, merged.base, commits, record_paths=record_paths, ambient=os.environ) for commits in histories
    ]
    plan = records.plan(
        base,
        published,
        late,
        schemas=schemas,
        history=records.MergeHistory(published_sides, late_sides, _creation_runs(vault, histories[1], record_paths - base.keys())),
    )
    if plan.needs_owner:
        return _owner_result(vault, tuple(merged.paths), plan.reason or "owner must reconcile records")
    expanded = dict(merged.paths)
    for path in plan.resolutions:
        expanded.setdefault(path, MergePath(base.get(path), late.get(path), published.get(path), conflicted=False))
    merged = replace(merged, paths=expanded)
    sha = commit_merge(
        vault,
        merged,
        plan.resolutions,
        author=sync_identity(),
        committer=COMMITTER,
        message="sync: merge records",
        trailers=[("A2kay-Principal", SYNC_PRINCIPAL)],
        config=SERVER_COMMIT_CONFIG,
        ambient=os.environ,
    )
    preserve(vault, sha, list(plan.asks))
    advance_merge(vault, merged, sha, ambient=os.environ)
    return git.MergeResult("merged", changed=plan.changed)


def _creation_runs(vault: Path, commits: Sequence[git.Commit], paths: set[str]) -> dict[str, str | None]:
    created: dict[str, str | None] = {}
    for commit in commits:
        if dict(commit.trailers).get("A2kay-Principal") == SYNC_PRINCIPAL:
            continue
        for path in set(commit.paths) & paths:
            exists = git.show_at(vault, path, commit.sha, ambient=os.environ) is not None
            existed = git.show_at(vault, path, f"{commit.sha}^", ambient=os.environ) is not None
            if exists and not existed:
                created[path] = dict(commit.trailers).get("A2kay-Job-Run")
    return created
