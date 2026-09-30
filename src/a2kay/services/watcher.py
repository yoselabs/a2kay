"""On-serve filesystem watcher: out-of-band edits → reconcile → bus (a2kay-fs-watcher).

a2kay's change bus fires on a2kay's *own* verb writes. An out-of-band edit
(Obsidian, ``git pull``) never calls a verb, so nothing fires and the index goes
stale until someone runs ``admin reconcile``. This on-serve service closes that
gap event-drivenly: it watches the vault with ``watchfiles`` (native FS events —
inotify/FSEvents), and on a debounced burst of ``.md`` changes runs the same
in-process ``admin.reconcile`` the reactive-reconcile path already uses, which
re-indexes the divergence AND publishes ``ChangeEvent``s so reactive jobs fire.

It is the *automatic driver* of reconcile — identical to what
``test_reactive_reconcile_e2e`` does by hand, on every FS burst instead of once.

A hand edit to a kind definition (``.a2kay/ontology/*.yml``) reloads the ontology and
re-indexes the vault: every reader holds the one store, so the edited kind applies at
once, and entities already indexed are re-derived under it.

After each burst the hand edits are committed to history as one "external edit"
(server-owned-history D9). While a merge conflict locks the knowledge base (D34) a burst is
someone resolving it: the watcher neither re-indexes nor commits, and the sync that
finishes the merge re-indexes everything.

Runs on **every** ``serve`` (freshness is index-only and needs no spoke); reactive
jobs additionally fire only when the job-trigger service (the spoke) is present.
a2kay's own writes are seen too but are harmless: ``reconcile`` is content-hash
based, so an already-indexed file shows no divergence → no bus event, no double
fire (worst case: a redundant scan, coalesced by the debounce), and the verb has
already committed them, so the batch finds nothing of theirs to commit.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

from watchfiles import awatch

from a2kay.core import vault_paths
from a2kay.services.history import History, commit_external_edits
from a2kay.services.history_sync import MergeLock

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    from a2kay.core.layout import VaultLayout
    from a2kay.core.write_scope import WriteScope
    from a2kay.services.ontology_store import OntologyStore

log = logging.getLogger(__name__)

# watchfiles' own DefaultFilter drops .git/__pycache__/editor-temp files. On top of
# that we only care about entity markdown and kind definitions.
_DEFAULT_DEBOUNCE_MS = 1600

WatchedChange = Literal["entity", "ontology"]


def classify_change(path: str, layout: VaultLayout) -> WatchedChange | None:
    """What a changed file means to a2kay, or ``None`` when it means nothing.

    Judged on the path RELATIVE to the vault, so the vault-path rules apply as they do to
    the walk — and a vault that itself lives under a dot-directory is still watched.
    """
    # Resolved on both sides: the OS reports real paths (macOS `/private/var/...`) for a
    # vault the layout may name through a symlink (`/var/...`).
    changed = Path(path).resolve()
    try:
        rel = changed.relative_to(layout.vault_root.resolve())
    except ValueError:
        return None
    if changed.parent == layout.ontology_dir.resolve() and changed.suffix == ".yml":
        return "ontology"
    return "entity" if vault_paths.is_indexable(rel) else None


class _WatcherComponents(Protocol):
    # Read-only members: `app.Components` is a frozen dataclass, so a read-write
    # protocol member is not satisfied by it (and would make the protocol invariant).
    @property
    def layout(self) -> VaultLayout: ...
    @property
    def ontology(self) -> OntologyStore: ...
    # AdminRouter, but its `reconcile` is decorator-wrapped; we only call
    # `.reconcile()` on it, so type it loosely rather than mismatch the wrapper.
    @property
    def admin_router(self) -> Any: ...
    @property
    def write_scope(self) -> WriteScope: ...
    @property
    def history(self) -> History: ...


class _ServeContextLike(Protocol):
    internal_url: str | None


def make_fs_watcher_service(
    components: _WatcherComponents,
    *,
    debounce_ms: int = _DEFAULT_DEBOUNCE_MS,
) -> Callable[[_ServeContextLike], Coroutine[Any, Any, None]]:
    """Build the on-serve FS-watcher service (one of the ``serve_services``).

    Returns ``async def service(ctx)``. It watches ``layout.vault_root`` and, per
    debounced burst, runs ``admin.reconcile`` in-process for entity edits — reusing the
    reactive-reconcile → bus path so out-of-band edits both refresh the index and fire
    reactive jobs — or, when a kind definition changed, reloads the ontology and runs
    ``admin.reindex``. Unlike the scheduler it is **not** spoke-gated: freshness is
    valuable on every serve. Cancelled cleanly on serve shutdown.
    """

    async def service(_ctx: _ServeContextLike) -> None:
        layout = components.layout
        lock = MergeLock(layout.vault_root)
        stop = asyncio.Event()
        try:
            async for changes in awatch(
                layout.vault_root,
                watch_filter=lambda _change, path: classify_change(path, layout) is not None,
                debounce=debounce_ms,
                stop_event=stop,
                recursive=True,
            ):
                if lock.locked():
                    continue
                try:
                    if any(classify_change(path, layout) == "ontology" for _change, path in changes):
                        _reload_ontology(components.ontology)
                        await components.admin_router.reindex()
                    else:
                        await components.admin_router.reconcile()
                    # The edit is the owner's; history keeps it like any other write (D9).
                    await commit_external_edits(components.write_scope, components.history)
                except Exception:
                    # A failure must not kill the watch loop.
                    log.exception("fs-watcher: could not apply an out-of-band change")
        except asyncio.CancelledError:
            stop.set()
            raise

    return service


def _reload_ontology(ontology: OntologyStore) -> None:
    ontology.load()
    for finding in ontology.load_findings():
        log.warning("fs-watcher: ontology reloaded with a finding: %s", finding)


__all__ = ["classify_change", "make_fs_watcher_service"]
