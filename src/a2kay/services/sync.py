"""Vault sync — one deliberate `synchronize` over git (a2kay-sync).

The a2kay sync *policy*. `synchronize` does the whole cycle — commit → pull →
reconcile → push — and is the single action an agent or operator invokes; there
are no raw git verbs. Agents care about git only for the one thing a human/agent
must decide: merge conflicts, which surface as nodes carrying git's clean *ours*
and *theirs* versions (never the marker-corrupted file), judged and resolved via
a normal `entity.update`.

The raw git porcelain lives in the :mod:`git_porcelain` package (the `git-sync`
seam); this module orchestrates it, owns the a2kay-domain mapping (path→node, the
sync-gate, mode policy), and translates the package's ``GitError`` into a2kay's typed
error at the seam. Reconcile is a separate concern (the caller passes it in); this
module never re-indexes and reconcile never commits.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import git_porcelain as git

# Re-export the porcelain surface that external callers reach through ``sync.X``
# (admin/discovery routers, tests). The mechanism lives in the git_porcelain package;
# sync.py stays the public sync surface + a2kay's error-translation seam.
from git_porcelain import is_repo, readiness, run_git, sync_status, unmerged_paths

from a2kay.core import uri as kay_uri
from a2kay.core.typed_errors import GitError, SyncConflictError, SyncValidationError
from a2kay.services.files import identity as files_identity
from a2kay.services.files import walk as files_walk
from a2kay.wire.models import SyncNodeRef, SyncResult

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.schema import EntityType
    from a2kay.services.validation import GateViolation

    # The sync-gate (two-gate-validation D-1): an injected callback that, given the
    # relative paths about to be committed, returns the NEW block-severity
    # violations. ``sync.py`` never imports ``ValidationService`` — the AdminRouter
    # builds the callback from its injected services, keeping this module pure sync
    # policy.
    SyncGate = Callable[[list[str]], list[GateViolation]]

_VALID_MODES = ("off", "pull-only", "full")

# POSIX-sh pre-commit hook (two-gate-validation D-4). It sets A2KAY_VAULT to the
# repo root (unless the operator overrode it) and shells to the a2kay gate
# entrypoint, which validates the staged files and exits non-zero on a new
# block-severity violation. Kept minimal + portable; a platform without sh simply
# relies on `synchronize` as the gate.
_PRECOMMIT_HOOK = """\
#!/bin/sh
# a2kay pre-commit gate (two-gate-validation). Installed by
# `a2kay admin install-precommit-hook`. Blocks a commit that introduces a NEW
# block-severity validation violation (one not in .a2kay/validation-baseline.yml).
: "${A2KAY_VAULT:=$(git rev-parse --show-toplevel)}"
export A2KAY_VAULT
exec python3 -m a2kay.cli.precommit
"""
_PUSH_RETRIES = 2


class SyncNode(Protocol):
    """What this module reads off an indexed node: where it is, and who it is."""

    @property
    def path(self) -> str | None: ...
    @property
    def type(self) -> str: ...
    @property
    def id(self) -> str: ...
    @property
    def uri(self) -> str: ...


class NodeSource(Protocol):
    """The slice of the graph sync needs — the nodes at some paths.

    Named rather than typed as :class:`~a2kay.services.graph_store.GraphStore`, which
    is a DuckDB handle with a 35-method surface. Sync reads ONE of them, to turn dirty
    or conflicted paths back into entity identities.

    A lookup, not ``all_nodes``: this used to scan every node in the graph once per
    dirty path, so a sync of N changed files in a vault of M entities built N times M rows.
    """

    def nodes_at_paths(self, rels: Sequence[str]) -> Sequence[SyncNode]: ...


def current_mode() -> str:
    """Sync mode from ``A2KAY_SYNC_MODE`` (default ``off``)."""
    mode = os.environ.get("A2KAY_SYNC_MODE", "off").strip().lower()
    return mode if mode in _VALID_MODES else "off"


def paths_to_nodes(vault: Path, rels: Sequence[str], schemas: dict[str, EntityType], graph: NodeSource) -> dict[str, dict[str, str] | None]:
    """The entity each vault-relative path belongs to, or ``None`` for non-entity dirt.

    The graph answers for indexed paths in one lookup. A path it has not indexed yet is
    asked of the file storage, so sync and the indexer name a file the same way (ADR
    0036): read with its frontmatter when the file is there, by its path alone when it
    is gone or unreadable (a deleted or conflicted file).
    """
    indexed = {n.path: {"type": n.type, "id": n.id, "uri": n.uri} for n in graph.nodes_at_paths(rels)}
    return {rel: indexed.get(rel) or _unindexed(vault, rel, schemas) for rel in rels}


def _unindexed(vault: Path, rel: str, schemas: dict[str, EntityType]) -> dict[str, str] | None:
    entity = files_walk.read_entity(vault, rel, schemas)
    if entity is not None:
        return {"type": entity.type, "id": entity.id, "uri": str(entity.uri)}
    try:
        found = files_identity.identify(rel, {}, schemas)
    except kay_uri.URIError:
        return None
    return None if found is None else {"type": found.type, "id": found.id, "uri": str(found.uri)}


def _classify_conflicts(vault: Path, paths: list[str], schemas: dict[str, EntityType], graph: NodeSource) -> SyncConflictError:
    nodes: list[dict[str, Any]] = []
    files: list[str] = []
    resolved = paths_to_nodes(vault, paths, schemas, graph)
    for rel in paths:
        node = resolved[rel]
        if node is None:
            files.append(rel)
        else:
            nodes.append({**node, "ours": git.show_stage(vault, 2, rel), "theirs": git.show_stage(vault, 3, rel)})
    return SyncConflictError(
        "pull left an unresolved merge; resolve these nodes via entity.update, then synchronize again",
        retryable=False,
        details={"conflicted_nodes": nodes, "conflicted_files": files},
    )


def _dirty_nodes(vault: Path, schemas: dict[str, EntityType], graph: NodeSource) -> list[dict[str, str]]:
    return [n for n in paths_to_nodes(vault, git.dirty_rels(vault), schemas, graph).values() if n is not None]


def _dirty_entity_paths(vault: Path, schemas: dict[str, EntityType], graph: NodeSource) -> list[str]:
    """Vault-relative paths of dirty files that resolve to an entity node.

    The sync-gate evaluates exactly these (non-entity dirt — attachments, config —
    is never gated). Path identity is what the gate needs; node identity is not.
    """
    return [r for r, n in paths_to_nodes(vault, git.dirty_rels(vault), schemas, graph).items() if n is not None]


def _default_message() -> str:
    return "a2kay sync"


def _write(vault: Path, *args: str) -> str:
    """Run a git write, translating the porcelain's ``GitError`` → a2kay's typed ``GitError``.

    The `git_porcelain` package raises its own host-agnostic ``git.GitError``; a2kay's
    error dispatcher keys on ``A2KayError.kind``, so a git failure that escapes the sync
    flow must surface as a2kay's ``GitError``. This is the seam.
    """
    try:
        return git.run_git(vault, *args)
    except git.GitError as exc:
        raise GitError(str(exc), retryable=exc.retryable, hint=exc.hint) from exc


async def synchronize(  # noqa: C901
    vault: Path,
    *,
    mode: str,
    schemas: dict[str, EntityType],
    graph: NodeSource,
    reconcile: Callable[[], Awaitable[Any]],
    # The write serialization this enters (ADR 0029). Spelled as the stdlib async
    # context-manager type rather than naming `WriteGuard`, for the same reason as
    # `NodeSource`: `synchronize` does `async with write_guard` and nothing else.
    write_guard: AbstractAsyncContextManager[Any],
    gate: SyncGate | None = None,
    message: str | None = None,
    dry_run: bool = False,
) -> SyncResult:
    """Commit → pull → reconcile → push, as one deliberate action (a2kay-sync).

    Conflicts raise :class:`SyncConflictError` (ours/theirs per node); the agent
    resolves via ``entity.update`` and calls again to resume. ``off`` is a no-op.

    C901 counts nine guards, all at one level: they are the phases named above, in
    order. Splitting them into helpers would thread a shared mutable `result` through
    four functions and scatter a sequence whose whole value is that you can read it
    top to bottom.
    """
    if not git.is_repo(vault):
        msg = "vault is not a git repository"
        raise GitError(msg, retryable=False, hint="git init the vault or set A2KAY_SYNC_MODE=off")

    if mode == "off":
        return SyncResult(mode=mode, dry_run=dry_run, disabled=True)

    # Resume an in-progress merge: still-markered → re-report; all clean → finish it.
    if git.merge_in_progress(vault):
        still = [p for p in git.unmerged_paths(vault) if git.has_conflict_markers(vault / p)]
        if still:
            raise _classify_conflicts(vault, still, schemas, graph)
        for rel in git.unmerged_paths(vault):
            _write(vault, "add", rel)
        _write(vault, "commit", "--no-edit")

    if dry_run:
        st = git.sync_status(vault)
        return SyncResult(
            mode=mode,
            dry_run=True,
            would_commit=[SyncNodeRef(**n) for n in _dirty_nodes(vault, schemas, graph)] if mode == "full" else [],
            ahead=st["ahead"],
            behind=st["behind"],
        )

    committed = pulled = False

    if mode == "full" and not git.sync_status(vault)["clean"]:
        # Sync-gate (D-1): validate the dirty entity nodes we are about to commit
        # BEFORE committing. A new block-severity violation aborts the sync with a
        # typed error and commits nothing — there is no force path (D-5).
        _run_gate(vault, schemas, graph, gate)
        async with write_guard:
            _write(vault, "add", "-A")
            _write(vault, "commit", "-m", message or _default_message())
        committed = True

    if git.has_upstream(vault):
        try:
            _write(vault, "pull", "--no-rebase", "--no-edit")
            pulled = True
        except GitError:
            unmerged = git.unmerged_paths(vault)
            if unmerged:
                raise _classify_conflicts(vault, unmerged, schemas, graph) from None
            raise

    # The reconcile RESULT is discarded on purpose: the caller only needs to know
    # whether one ran, and the reconciler reports its own findings through audit.
    reconciled = False
    if pulled or committed:
        await reconcile()
        reconciled = True

    if mode == "full":
        _push_with_retry(vault, schemas, graph)

    return SyncResult(mode=mode, committed=committed, pulled=pulled, pushed=mode == "full", reconciled=reconciled)


def _run_gate(vault: Path, schemas: dict[str, EntityType], graph: NodeSource, gate: SyncGate | None) -> None:
    """Run the sync-gate over the dirty entity paths; raise on any new violation (D-1).

    No gate injected or no dirty entity nodes → nothing to gate. A non-empty result
    aborts with a typed ``SyncValidationError`` (no commit, no force path).
    """
    if gate is None:
        return
    dirty_paths = _dirty_entity_paths(vault, schemas, graph)
    if not dirty_paths:
        return
    violations = gate(dirty_paths)
    if violations:
        msg = "sync blocked: new block-severity validation violations; fix the node(s) or edit the baseline"
        raise SyncValidationError(
            msg,
            retryable=False,
            details={"violations": [{"path": v.path, "check": v.check} for v in violations]},
        )


def _push_with_retry(vault: Path, schemas: dict[str, EntityType], graph: NodeSource) -> None:
    """Push; on a non-fast-forward rejection re-pull + re-push, bounded."""
    for attempt in range(_PUSH_RETRIES + 1):
        try:
            _write(vault, "push")
        except GitError as exc:
            msg = str(exc).lower()
            is_non_ff = "fast-forward" in msg or "rejected" in msg
            if attempt == _PUSH_RETRIES or not is_non_ff:
                raise
            _write(vault, "pull", "--no-rebase", "--no-edit")
            unmerged = git.unmerged_paths(vault)
            if unmerged:
                raise _classify_conflicts(vault, unmerged, schemas, graph) from exc
        else:
            return


def install_precommit_hook(vault: Path) -> Path:
    """Write the executable ``pre-commit`` gate into the vault repo's hooks folder (D-4).

    The only code that writes into ``.git/``, and only when an operator asks for it.
    Returns the hook's path."""
    git_dir = Path(git.run_git(vault, "rev-parse", "--git-dir", check=False).strip())
    hooks_dir = (git_dir if git_dir.is_absolute() else vault / git_dir) / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook = hooks_dir / "pre-commit"
    hook.write_text(_PRECOMMIT_HOOK, encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return hook


__all__ = [
    "current_mode",
    "install_precommit_hook",
    "is_repo",
    "paths_to_nodes",
    "readiness",
    "run_git",
    "sync_status",
    "synchronize",
    "unmerged_paths",
]
