from __future__ import annotations

import os
from dataclasses import replace
from typing import TYPE_CHECKING

import git_porcelain as git
from atomic_io import atomic_write_text
from git_porcelain.history import log_range
from git_porcelain.tree_merge import MergePath, advance_merge, commit_merge

from a2kay.core.writes.read_only import SYNC_PRINCIPAL
from a2kay.services.files.placement import RETIRED_IDS
from a2kay.services.files.renumber import Reservations
from a2kay.services.git_blobs import Blobs
from a2kay.services.history.commits import COMMITTER, SERVER_COMMIT_CONFIG
from a2kay.services.history.side_history import sides as read_sides
from a2kay.services.history.sync import limits, modes, records, snapshots
from a2kay.services.history.sync.notices import preserve
from a2kay.services.history.sync.selection import Selection
from a2kay.services.history.sync.support import sync_identity
from a2kay.services.history.sync.trees import merge_tree

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from git_porcelain.tree_merge import TreeMerge


def merge(vault: Path, upstream: str) -> git.MergeResult:
    with limits.bounded():
        merged = None
        try:
            if git.status(vault, ambient=os.environ):
                return git.MergeResult("blocked", error="record sync requires a clean index and working tree")
            merged = merge_tree(vault, "HEAD", upstream, ambient=os.environ)
            return resolve(vault, merged)
        except records.OwnerRequiredError as exc:
            return _owner_result(vault, exc.paths or (tuple(merged.paths) if merged is not None else ()), str(exc))
        except (ValueError, TimeoutError, git.GitTimeout) as exc:
            return git.MergeResult("blocked", error=str(exc))


def _owner_result(vault: Path, paths: tuple[str, ...], reason: str) -> git.MergeResult:
    directory = git.git_dir(vault)
    if directory is None:
        raise records.OwnerRequiredError(reason)
    atomic_write_text(directory / "record-merge-owner", reason)
    return git.MergeResult("conflict", conflicted=paths, error=reason)


def resolve(vault: Path, merged: TreeMerge, advance: Callable[[Path, TreeMerge, str], None] | None = None) -> git.MergeResult:
    with limits.bounded(), Blobs(vault, os.environ) as blobs:
        selected = Selection.load(vault, (merged.base, merged.theirs, merged.ours, merged.tree), blobs, os.environ)
        return _resolve_selected(vault, merged, selected, advance)


def _resolve_selected(
    vault: Path, merged: TreeMerge, selected: Selection, advance: Callable[[Path, TreeMerge, str], None] | None = None
) -> git.MergeResult:
    base, published, late = selected.snapshots()
    protected = tuple(
        path
        for path in base.keys() | published.keys() | late.keys()
        if path != RETIRED_IDS
        and path.startswith((".a2kay/", "ontology/"))
        and published.get(path) != late.get(path)
        and base.get(path) not in {published.get(path), late.get(path)}
    )
    if protected:
        return _owner_result(vault, protected, f"owner must reconcile settings on both sides: {', '.join(sorted(protected))}")
    schemas = selected.schemas
    record_paths = {
        path for files in (base, published, late) for path, data in files.items() if snapshots.identity(path, data, schemas) is not None
    }
    record_paths.update(
        path
        for path in (published.keys() & late.keys()) - base.keys()
        if snapshots.record(published[path]) is not None and snapshots.record(late[path]) is not None
    )
    histories = [log_range(vault, merged.base, tip, ambient=os.environ) for tip in (merged.theirs, merged.ours)]
    published_sides, late_sides = [read_sides(merged.base, commits, record_paths, selected.read_record) for commits in histories]
    limits.remaining("planning record resolutions")
    plan = records.plan(
        base,
        published,
        late,
        schemas=schemas,
        history=records.MergeHistory(
            published_sides,
            late_sides,
            _creation_runs(histories[1], record_paths - base.keys(), selected),
            Reservations(frozenset(selected.occupied), frozenset(selected.occupied_paths)),
        ),
    )
    if plan.needs_owner:
        return _owner_result(vault, tuple(merged.paths), plan.reason or "owner must reconcile records")
    resolutions = _changed_resolutions(selected, plan, merged)
    merged, sha = _commit(vault, merged, replace(plan, resolutions=resolutions), histories, selected)
    if advance is None:
        advance_merge(vault, merged, sha, ambient=os.environ)
    else:
        advance(vault, merged, sha)
    return git.MergeResult("merged", changed=plan.changed)


def _changed_resolutions(selected: Selection, plan: records.MergePlan, merged: TreeMerge) -> dict[str, bytes | None]:
    tree = selected.reader.tree(merged.tree)
    if tree is None:
        msg = "cannot read merged tree"
        raise ValueError(msg)
    return {
        path: value
        for path, value in plan.resolutions.items()
        if path in merged.paths or value != (selected.blobs.read(tree.files[path][1]) if path in tree.files else None)
    }


def _commit(
    vault: Path,
    merged: TreeMerge,
    plan: records.MergePlan,
    histories: Sequence[Sequence[git.Commit]],
    selected: Selection | None = None,
) -> tuple[TreeMerge, str]:
    reader = selected.reader if selected is not None else limits.reader(vault, os.environ)
    blobs = selected.blobs if selected is not None else None
    merged, resolutions, mode_notices, decided = modes.prepare(reader, merged, plan, histories, blobs)
    expanded = dict(merged.paths)
    for path in resolutions.keys() | merged.paths.keys():
        expanded.setdefault(path, MergePath(None, None, None, conflicted=False))
        if path in decided:
            expanded[path] = replace(expanded[path], conflicted=False)
    merged = replace(merged, paths=expanded)
    limits.remaining("committing merge records")
    sha = commit_merge(
        vault,
        merged,
        resolutions,
        author=sync_identity(),
        committer=COMMITTER,
        message="sync: merge records",
        trailers=[("A2kay-Principal", SYNC_PRINCIPAL)],
        config=SERVER_COMMIT_CONFIG,
        ambient=os.environ,
    )
    preserve(vault, sha, [*plan.asks, *mode_notices])
    return merged, sha


def _creation_runs(commits: Sequence[git.Commit], paths: set[str], selected: Selection) -> dict[str, str | None]:
    created: dict[str, str | None] = {}
    for commit in commits:
        if dict(commit.trailers).get("A2kay-Principal") == SYNC_PRINCIPAL:
            continue
        for path in set(commit.paths) & paths:
            exists = selected.read_record(path, commit.sha) is not None
            existed = selected.read_record(path, f"{commit.sha}^") is not None
            if exists and not existed:
                created[path] = dict(commit.trailers).get("A2kay-Job-Run")
    return created
