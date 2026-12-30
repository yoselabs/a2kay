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

_DEFAULT_DEBOUNCE_MS = 1600

WatchedChange = Literal["entity", "ontology"]


def _vault_rel(path: str, layout: VaultLayout) -> Path | None:
    try:
        return Path(path).resolve().relative_to(layout.vault_root.resolve())
    except ValueError:
        return None


def classify_change(path: str, layout: VaultLayout) -> WatchedChange | None:
    rel = _vault_rel(path, layout)
    if rel is None:
        return None
    changed = Path(path).resolve()
    if changed.parent in {layout.ontology_dir.resolve(), layout.aspects_dir.resolve()} and changed.suffix == ".yml":
        return "ontology"
    if changed == layout.plugin_marker.resolve():
        return "ontology"
    return "entity" if vault_paths.is_indexable(rel) else None


class _AdminRouterLike(Protocol):
    def reindex(self) -> Awaitable[object]: ...
    def reconcile_paths(self, paths: Sequence[str]) -> Awaitable[ReconcileResult]: ...


class _WatcherComponents(Protocol):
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
                    await commit_external_edits(components.write_scope, components.history)
                except Exception:
                    log.exception("fs-watcher: could not apply an out-of-band change", exc_info=RuntimeError("details withheld"))
        except asyncio.CancelledError:
            stop.set()
            raise

    return service


async def _apply_entity_burst(components: _WatcherComponents, changes: set[tuple[Change, str]]) -> None:
    layout = components.layout
    rels = sorted({str(rel) for _change, path in changes if (rel := _vault_rel(path, layout)) is not None})
    async with components.write_scope(label=EXTERNAL_EDIT, principal="fs"):
        own = components.write_scope.own_writes
        pending = [rel for rel in rels if own is None or not own.matches(rel)]
        if not pending:
            return
        report: ReconcileResult = await components.admin_router.reconcile_paths(pending)
        await stamp_hand_edits(components, [*report.created, *report.modified], at=datetime.now(UTC))


async def stamp_hand_edits(components: _StampComponents, diverged: Sequence[str], *, at: datetime) -> list[str]:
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
    for _finding in ontology.load_findings():
        log.warning("fs-watcher: ontology reloaded with a finding; the owner should run `a2kay doctor` locally")


__all__ = ["classify_change", "make_fs_watcher_service", "stamp_hand_edits"]
