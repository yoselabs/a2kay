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

A hand edit to a kind definition (``.a2kay/ontology/*.yml``), an aspect (``.a2kay/aspects/*.yml``)
or the plugin marker reloads the ontology and re-indexes the vault: every reader holds the one store, so the edited kind applies at
once, and entities already indexed are re-derived under it.

After each burst the hand edits are committed to history as one "external edit"
(server-owned-history D9). While a merge conflict locks the knowledge base (D34) a burst is
someone resolving it: the watcher neither re-indexes nor commits, and the sync that
finishes the merge re-indexes everything.

Runs on **every** ``serve`` (freshness is index-only and needs no spoke); reactive
jobs additionally fire only when the job-trigger service (the spoke) is present.

A burst is reconciled **scoped** to its own paths, never the whole vault: a full scan
hashes every file on the event loop (seconds to a minute on a large vault) and froze
every session after each a2kay write. a2kay's own writes are dropped before that: the
write scope records each path it wrote with its content hash, and a burst path whose
bytes still match is a2kay's echo. The filter runs inside the write scope, so a write
whose files are on disk but whose scope is still open finishes (and records) first.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

from watchfiles import Change, awatch

from a2kay.core.uri import parse as parse_uri
from a2kay.core.vault import vault_paths
from a2kay.services.history.commits import EXTERNAL_EDIT, History, commit_external_edits
from a2kay.services.history.sync import MergeLock

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine, Sequence

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.write_scope import WriteScope
    from a2kay.services.files.store import VaultEntityStore
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.wire.models import ReconcileResult

log = logging.getLogger(__name__)

# watchfiles' own DefaultFilter drops .git/__pycache__/editor-temp files. On top of
# that we only care about entity markdown and kind definitions.
_DEFAULT_DEBOUNCE_MS = 1600

WatchedChange = Literal["entity", "ontology"]


def _vault_rel(path: str, layout: VaultLayout) -> Path | None:
    # Resolved on both sides: the OS reports real paths (macOS `/private/var/...`) for a
    # vault the layout may name through a symlink (`/var/...`).
    try:
        return Path(path).resolve().relative_to(layout.vault_root.resolve())
    except ValueError:
        return None


def classify_change(path: str, layout: VaultLayout) -> WatchedChange | None:
    """What a changed file means to a2kay, or ``None`` when it means nothing.

    Judged on the path RELATIVE to the vault, so the vault-path rules apply as they do to
    the walk — and a vault that itself lives under a dot-directory is still watched.
    """
    rel = _vault_rel(path, layout)
    if rel is None:
        return None
    changed = Path(path).resolve()
    # A kind, an aspect a plugin declares, or the marker that lists the installed plugins.
    if changed.parent in {layout.ontology_dir.resolve(), layout.aspects_dir.resolve()} and changed.suffix == ".yml":
        return "ontology"
    if changed == layout.plugin_marker.resolve():
        return "ontology"
    return "entity" if vault_paths.is_indexable(rel) else None


class _AdminRouterLike(Protocol):
    """The slice of ``AdminRouter`` the watcher calls; its verbs are decorator-wrapped."""

    def reindex(self) -> Awaitable[object]: ...
    def reconcile_paths(self, paths: Sequence[str]) -> Awaitable[ReconcileResult]: ...


class _WatcherComponents(Protocol):
    # Read-only members: `app.Components` is a frozen dataclass, so a read-write
    # protocol member is not satisfied by it (and would make the protocol invariant).
    @property
    def layout(self) -> VaultLayout: ...
    @property
    def ontology(self) -> OntologyStore: ...
    @property
    def admin_router(self) -> _AdminRouterLike: ...
    @property
    def write_scope(self) -> WriteScope: ...
    @property
    def history(self) -> History: ...
    @property
    def graph(self) -> GraphReads: ...
    @property
    def entity_store(self) -> VaultEntityStore: ...


class _StampComponents(Protocol):
    @property
    def write_scope(self) -> WriteScope: ...
    @property
    def history(self) -> History: ...
    @property
    def graph(self) -> GraphReads: ...
    @property
    def entity_store(self) -> VaultEntityStore: ...


class _ServeContextLike(Protocol):
    internal_url: str | None


def make_fs_watcher_service(
    components: _WatcherComponents,
    *,
    debounce_ms: int = _DEFAULT_DEBOUNCE_MS,
) -> Callable[[_ServeContextLike], Coroutine[object, object, None]]:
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
                        await _apply_entity_burst(components, changes)
                    # The edit is the owner's; history keeps it like any other write (D9).
                    await commit_external_edits(components.write_scope, components.history)
                except Exception:
                    # A failure must not kill the watch loop.
                    log.exception("fs-watcher: could not apply an out-of-band change")
        except asyncio.CancelledError:
            stop.set()
            raise

    return service


async def _apply_entity_burst(components: _WatcherComponents, changes: set[tuple[Change, str]]) -> None:
    """Drop a2kay's own echo, then reconcile only the paths left (unblock-the-loop D1)."""
    layout = components.layout
    rels = sorted({str(rel) for _change, path in changes if (rel := _vault_rel(path, layout)) is not None})
    # Inside the scope: a write still in flight (file on disk, scope open) finishes and
    # records its paths before the filter looks.
    async with components.write_scope(label=EXTERNAL_EDIT, principal="fs"):
        own = components.write_scope.own_writes
        pending = [rel for rel in rels if own is None or not own.matches(rel)]
        if not pending:
            return
        report: ReconcileResult = await components.admin_router.reconcile_paths(pending)
        await stamp_hand_edits(components, [*report.created, *report.modified], at=datetime.now(UTC))


async def stamp_hand_edits(components: _StampComponents, diverged: Sequence[str], *, at: datetime) -> list[str]:
    """Stamp ``updated`` on each entity a hand edit changed. Returns the paths stamped.

    ``diverged`` is what reconcile found changed on disk. In a vault under history only
    the paths git also reports dirty are stamped: a file a ``git pull`` brought in is
    clean, and stamping it would turn someone else's edit into a local one. A vault with
    no history has no pull, so every divergence is a hand edit.
    """
    if not diverged:
        return []
    async with components.write_scope():
        dirty: set[str] | None = None
        if components.history.health().tracked:
            dirty = {entry.path for entry in components.history.dirty()}
        stamped: list[str] = []
        for node in components.graph.nodes_at_paths([rel for rel in diverged if dirty is None or rel in dirty]):
            components.entity_store.stamp_external_edit(parse_uri(node.uri), at)
            stamped.append(node.path or "")
        return stamped


def _reload_ontology(ontology: OntologyStore) -> None:
    ontology.load()
    for finding in ontology.load_findings():
        log.warning("fs-watcher: ontology reloaded with a finding: %s", finding)


__all__ = ["classify_change", "make_fs_watcher_service", "stamp_hand_edits"]
