"""Vault sync — one deliberate `synchronize` over git (a2kay-sync).

The only git-touching surface. `synchronize` does the whole cycle —
commit → pull → reconcile → push — and is the single action an agent or operator
invokes; there are no raw git verbs. Agents care about git only for the one thing
a human/agent must decide: merge conflicts, which surface as nodes carrying git's
clean *ours* and *theirs* versions (never the marker-corrupted file), judged and
resolved via a normal `entity.update`.

Subprocess discipline mirrors the claude-code-cli adapter: fail loud, and set
`GIT_TERMINAL_PROMPT=0` so missing credentials error instead of hanging a serve
process on a prompt. Reconcile is a separate concern (the caller passes it in);
this module never re-indexes and reconcile never commits.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core import file_pattern as fp
from a2kay.core import uri as kay_uri
from a2kay.core.typed_errors import GitError, SyncConflictError, SyncValidationError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from a2kay.core.schema import EntityType
    from a2kay.core.write_guard import WriteGuard
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.validation import GateViolation

    # The sync-gate (two-gate-validation D-1): an injected callback that, given the
    # relative paths about to be committed, returns the NEW block-severity
    # violations. ``sync.py`` never imports ``ValidationService`` — the AdminRouter
    # builds the callback from its injected services, keeping this module pure git
    # mechanics.
    SyncGate = Callable[[list[str]], list[GateViolation]]

_GIT = "git"
_VALID_MODES = ("off", "pull-only", "full")
_PUSH_RETRIES = 2


def _git_env() -> dict[str, str]:
    """Child env that fails loud instead of prompting for credentials."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    return env


def run_git(vault: Path, *args: str, check: bool = True) -> str:
    """Run ``git -C <vault> <args>`` fail-loud; return stdout."""
    if shutil.which(_GIT) is None:
        raise GitError("git not found on PATH", retryable=False, hint="install git or disable sync")
    try:
        proc = subprocess.run(
            [_GIT, "-C", str(vault), *args],
            check=False,
            capture_output=True,
            text=True,
            env=_git_env(),
        )
    except OSError as exc:  # pragma: no cover - exec failure
        raise GitError(f"failed to invoke git: {exc}", retryable=False) from exc
    if check and proc.returncode != 0:
        raise GitError(f"git {args[0] if args else ''} exited {proc.returncode}: {proc.stderr.strip()[:300]}", retryable=False)
    return proc.stdout


def is_repo(vault: Path) -> bool:
    if shutil.which(_GIT) is None:
        return False
    out = run_git(vault, "rev-parse", "--is-inside-work-tree", check=False).strip()
    return out == "true"


def current_mode() -> str:
    """Sync mode from ``A2KAY_SYNC_MODE`` (default ``off``)."""
    mode = os.environ.get("A2KAY_SYNC_MODE", "off").strip().lower()
    return mode if mode in _VALID_MODES else "off"


def _has_upstream(vault: Path) -> bool:
    out = run_git(vault, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}", check=False)
    return bool(out.strip()) and "fatal" not in out.lower()


def _merge_in_progress(vault: Path) -> bool:
    git_dir = run_git(vault, "rev-parse", "--git-dir", check=False).strip()
    if not git_dir:
        return False
    base = Path(git_dir)
    merge_head = (base if base.is_absolute() else vault / base) / "MERGE_HEAD"
    return merge_head.exists()


def sync_status(vault: Path) -> dict[str, Any]:
    """Branch / clean / changed count / ahead-behind / merge-in-progress (no network)."""
    branch = run_git(vault, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip() or "HEAD"
    porcelain = run_git(vault, "status", "--porcelain", check=False).strip()
    changed = len([ln for ln in porcelain.splitlines() if ln.strip()])
    ahead = behind = 0
    if _has_upstream(vault):
        counts = run_git(vault, "rev-list", "--left-right", "--count", "@{upstream}...HEAD", check=False).split()
        if len(counts) == 2:
            behind, ahead = int(counts[0]), int(counts[1])
    return {
        "branch": branch,
        "clean": changed == 0,
        "changed_files": changed,
        "ahead": ahead,
        "behind": behind,
        "conflict_paused": _merge_in_progress(vault),
    }


def readiness(vault: Path, *, check_push: bool = True) -> dict[str, Any]:
    """Is git usable here? (repo / identity / remote / push access). Never raises.

    ``check_push=False`` skips the network ``ls-remote`` probe — used by ``intro``,
    which must stay local/fast; ``push_access`` is then reported as ``None``.
    """
    if not is_repo(vault):
        return {"is_repo": False, "identity": False, "remote": False, "push_access": False}
    email = run_git(vault, "config", "user.email", check=False).strip()
    remote = run_git(vault, "remote", check=False).strip()
    push_access: bool | None = None
    if check_push and remote:
        try:
            run_git(vault, "ls-remote", "--exit-code", check=True)
            push_access = True
        except GitError:
            push_access = False
    return {"is_repo": True, "identity": bool(email), "remote": bool(remote), "push_access": push_access}


def unmerged_paths(vault: Path) -> list[str]:
    out = run_git(vault, "diff", "--name-only", "--diff-filter=U", check=False)
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def has_conflict_markers(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return "<<<<<<<" in text and ">>>>>>>" in text


def _show_stage(vault: Path, stage: int, rel: str) -> str:
    """The clean blob for an index stage (1 base, 2 ours, 3 theirs); '' if absent."""
    return run_git(vault, "show", f":{stage}:{rel}", check=False)


def path_to_node(rel: str, schemas: dict[str, EntityType], graph: GraphStore) -> dict[str, str] | None:
    """Resolve a vault-relative path to a node identity (graph first, pattern fallback)."""
    for n in graph.all_nodes():
        if n.path == rel:
            return {"type": n.entity_type, "id": n.id, "uri": n.uri}
    for name, schema in schemas.items():
        caps = fp.reverse_match(schema.file_pattern, rel)
        if caps is not None:
            eid = caps.get("id", "")
            return {"type": name, "id": eid, "uri": str(kay_uri.build(name, eid)) if eid else ""}
    return None


def _classify_conflicts(vault: Path, paths: list[str], schemas: dict[str, EntityType], graph: GraphStore) -> SyncConflictError:
    nodes: list[dict[str, Any]] = []
    files: list[str] = []
    for rel in paths:
        node = path_to_node(rel, schemas, graph)
        if node is None:
            files.append(rel)
        else:
            nodes.append({**node, "ours": _show_stage(vault, 2, rel), "theirs": _show_stage(vault, 3, rel)})
    return SyncConflictError(
        "pull left an unresolved merge; resolve these nodes via entity.update, then synchronize again",
        retryable=False,
        details={"conflicted_nodes": nodes, "conflicted_files": files},
    )


def _dirty_rels(vault: Path) -> list[str]:
    # -uall lists each untracked FILE (git otherwise collapses an untracked dir).
    out = run_git(vault, "status", "--porcelain", "-uall", check=False)
    return [ln[3:].strip() for ln in out.splitlines() if ln.strip()]


def _dirty_nodes(vault: Path, schemas: dict[str, EntityType], graph: GraphStore) -> list[dict[str, str]]:
    return [n for n in (path_to_node(r, schemas, graph) for r in _dirty_rels(vault)) if n is not None]


def _dirty_entity_paths(vault: Path, schemas: dict[str, EntityType], graph: GraphStore) -> list[str]:
    """Vault-relative paths of dirty files that resolve to an entity node.

    The sync-gate evaluates exactly these (non-entity dirt — attachments, config —
    is never gated). Path identity is what the gate needs; node identity is not.
    """
    return [r for r in _dirty_rels(vault) if path_to_node(r, schemas, graph) is not None]


def _default_message() -> str:
    return "a2kay sync"


async def synchronize(
    vault: Path,
    *,
    mode: str,
    schemas: dict[str, EntityType],
    graph: GraphStore,
    reconcile: Callable[[], Awaitable[Any]],
    write_guard: WriteGuard,
    gate: SyncGate | None = None,
    message: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Commit → pull → reconcile → push, as one deliberate action (a2kay-sync).

    Conflicts raise :class:`SyncConflictError` (ours/theirs per node); the agent
    resolves via ``entity.update`` and calls again to resume. ``off`` is a no-op.
    """
    if not is_repo(vault):
        raise GitError("vault is not a git repository", retryable=False, hint="git init the vault or set A2KAY_SYNC_MODE=off")

    result: dict[str, Any] = {
        "mode": mode,
        "dry_run": dry_run,
        "committed": False,
        "pulled": False,
        "pushed": False,
        "reconcile": None,
        "conflicted_nodes": [],
        "conflicted_files": [],
        "would_commit": [],
    }
    if mode == "off":
        result["disabled"] = True
        return result

    # Resume an in-progress merge: still-markered → re-report; all clean → finish it.
    if _merge_in_progress(vault):
        still = [p for p in unmerged_paths(vault) if has_conflict_markers(vault / p)]
        if still:
            raise _classify_conflicts(vault, still, schemas, graph)
        for rel in unmerged_paths(vault):
            run_git(vault, "add", rel)
        run_git(vault, "commit", "--no-edit")

    if dry_run:
        st = sync_status(vault)
        result["would_commit"] = _dirty_nodes(vault, schemas, graph) if mode == "full" else []
        result["ahead"], result["behind"] = st["ahead"], st["behind"]
        result["conflict_paused"] = st["conflict_paused"]
        return result

    if mode == "full" and not sync_status(vault)["clean"]:
        # Sync-gate (D-1): validate the dirty entity nodes we are about to commit
        # BEFORE committing. A new block-severity violation aborts the sync with a
        # typed error and commits nothing — there is no force path (D-5).
        _run_gate(vault, schemas, graph, gate)
        async with write_guard:
            run_git(vault, "add", "-A")
            run_git(vault, "commit", "-m", message or _default_message())
        result["committed"] = True

    if _has_upstream(vault):
        try:
            run_git(vault, "pull", "--no-rebase", "--no-edit")
            result["pulled"] = True
        except GitError:
            unmerged = unmerged_paths(vault)
            if unmerged:
                raise _classify_conflicts(vault, unmerged, schemas, graph) from None
            raise

    if result["pulled"] or result["committed"]:
        result["reconcile"] = await reconcile()

    if mode == "full":
        _push_with_retry(vault, schemas, graph)
        result["pushed"] = True

    return result


def _run_gate(vault: Path, schemas: dict[str, EntityType], graph: GraphStore, gate: SyncGate | None) -> None:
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
        raise SyncValidationError(
            "sync blocked: new block-severity validation violations; fix the node(s) or edit the baseline",
            retryable=False,
            details={"violations": [{"path": v.path, "check": v.check} for v in violations]},
        )


def _push_with_retry(vault: Path, schemas: dict[str, EntityType], graph: GraphStore) -> None:
    """Push; on a non-fast-forward rejection re-pull + re-push, bounded."""
    for attempt in range(_PUSH_RETRIES + 1):
        try:
            run_git(vault, "push")
            return
        except GitError as exc:
            msg = str(exc).lower()
            is_non_ff = "fast-forward" in msg or "rejected" in msg
            if attempt == _PUSH_RETRIES or not is_non_ff:
                raise
            run_git(vault, "pull", "--no-rebase", "--no-edit")
            unmerged = unmerged_paths(vault)
            if unmerged:
                raise _classify_conflicts(vault, unmerged, schemas, graph) from exc


__all__ = [
    "current_mode",
    "is_repo",
    "path_to_node",
    "readiness",
    "run_git",
    "sync_status",
    "synchronize",
    "unmerged_paths",
]
