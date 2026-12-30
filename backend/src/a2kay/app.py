from __future__ import annotations

import contextlib
import logging
import os
import sqlite3
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from sqlite_sidecar import is_corruption, prepare

from a2kay.bootstrap.install import DEFAULT_PLUGIN, install_bootstrap
from a2kay.core.events import ChangeEventBus
from a2kay.core.typed_errors import DerivedStoreDamagedError, NotAVaultError, StorageModeError
from a2kay.core.vault.layout import VaultLayout
from a2kay.core.vault.owner_lock import OwnerLock
from a2kay.core.vault.storage_mode import require_storage, sync_service
from a2kay.core.vault.vault_config import read_vault_config
from a2kay.core.vault.vault_format import require_format, write_format
from a2kay.core.writes.leases import LeaseRegistry
from a2kay.core.writes.write_guard import WriteGuard
from a2kay.core.writes.write_scope import WriteScope
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.routers.job_health import JobHealth
from a2kay.routers.meta import MetaRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.routers.search import SearchRouter
from a2kay.services.audit.feedback_store import FeedbackStore
from a2kay.services.audit.middleware import AuditEmitter
from a2kay.services.audit.store import AuditStore
from a2kay.services.derived_store import set_aside
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from a2kay.services.history.commits import GitHistory
from a2kay.services.history.sync import MergeLock
from a2kay.services.indexes import IndexSet
from a2kay.services.jobs.budgets import job_budgets
from a2kay.services.jobs.history import JobErrorLog
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.reconciler import reconcile
from a2kay.services.search.index import SearchStore
from a2kay.services.search.retrieval import Retrieval
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence

    from a2kay.core.vault.vault_config import VaultConfig
    from a2kay.routers._base import Router

log = logging.getLogger(__name__)

_component_observers: ContextVar[tuple[Callable[[Components], object], ...]] = ContextVar("component_observers", default=())


@contextlib.contextmanager
def observe_components(observer: Callable[[Components], object]) -> Generator[None]:
    token = _component_observers.set((*_component_observers.get(), observer))
    try:
        yield
    finally:
        _component_observers.reset(token)


ROUTER_TYPES = (OntologyRouter, EntityRouter, GraphRouter, AdminRouter, MetaRouter, SearchRouter)


@dataclass(frozen=True)
class Components:
    """The wired a2kay service graph for one instance/vault."""

    layout: VaultLayout
    ontology: OntologyStore
    graph: GraphStore
    audit: AuditStore
    search: SearchStore
    retrieval: Retrieval
    events: ChangeEventBus
    validation: ValidationService
    entity_store: VaultEntityStore
    emitter: AuditEmitter
    write_scope: WriteScope
    history: GitHistory
    leases: LeaseRegistry
    ontology_router: OntologyRouter
    entity_router: EntityRouter
    graph_router: GraphRouter
    admin_router: AdminRouter
    meta_router: MetaRouter
    search_router: SearchRouter
    owner: OwnerLock
    job_health: JobHealth

    @property
    def routers(self) -> list[Router]:
        return [
            self.ontology_router,
            self.entity_router,
            self.graph_router,
            self.admin_router,
            self.meta_router,
            self.search_router,
        ]

    def close(self) -> None:
        for store in (self.graph, self.emitter, self.search):
            with contextlib.suppress(Exception):
                store.close()
        self.owner.release()


def init_vault(
    instance: str = "default",
    *,
    vault_root: Path | None = None,
    config_root: Path | None = None,
    plugin: str | Sequence[str] | None = None,
) -> VaultLayout:
    layout = VaultLayout.resolve(instance, vault_root, config_root)
    if not layout.is_vault() and (service := sync_service(layout.vault_root, Path.home())) is not None:
        msg = (
            f"this folder is inside a synced folder ({service}); a vault keeps its history in git, and git's FAQ says never to sync a "
            "repository with a cloud service. Make the vault in a plain folder, such as ~/Knowledge/Vault."
        )
        raise StorageModeError(msg, details={"vault": str(layout.vault_root), "storage": "git", "service": service})
    layout.scaffold_config()
    layout.ensure_git_files()
    layout.ensure_derived()
    if not layout.is_vault():
        selected = plugin if plugin is not None else os.environ.get("A2KAY_PLUGIN", DEFAULT_PLUGIN)
        install_bootstrap(layout, plugin=selected)
        write_format(layout.vault_root)
    return layout


def _open_owned_stores(layout: VaultLayout, stores: contextlib.ExitStack) -> tuple[GraphStore, AuditStore, SearchStore]:
    for derived in (layout.graph_db, layout.search_db, layout.embed_cache):
        prepare(derived)
    graph = stores.enter_context(contextlib.closing(GraphStore.open(layout.graph_db)))
    audit = stores.enter_context(contextlib.closing(AuditStore.open(layout.audit_log)))
    search = stores.enter_context(contextlib.closing(SearchStore.open(layout.search_db, cache=layout.embed_cache)))
    return graph, audit, search


def _first_light(
    layout: VaultLayout, ontology: OntologyStore, graph: GraphStore, search: SearchStore, stores: contextlib.ExitStack
) -> GraphStore:
    try:
        indexes = IndexSet.of(layout.vault_root, ontology, graph, search if search.is_built() else None)
        reconcile(layout.vault_root, ontology.schemas, graph, indexes)
    except (sqlite3.DatabaseError, DerivedStoreDamagedError) as exc:
        damaged = exc.details.get("store") == "graph" if isinstance(exc, DerivedStoreDamagedError) else is_corruption(exc)
        if not damaged:
            raise
        with contextlib.suppress(sqlite3.Error):
            graph.close()
        set_aside(layout.graph_db)
        graph = stores.enter_context(contextlib.closing(GraphStore.open(layout.graph_db)))
        index_vault(layout.vault_root, ontology.schemas, graph)
    return graph


@dataclass(frozen=True)
class _Opened:
    """What `build_components` has opened and checked before it wires anything over it."""

    layout: VaultLayout
    instance: str
    settings: VaultConfig
    ontology: OntologyStore
    graph: GraphStore
    audit: AuditStore
    search: SearchStore
    validation: ValidationService
    owner: OwnerLock


class _WriteSide(NamedTuple):
    history: GitHistory
    write_scope: WriteScope
    leases: LeaseRegistry
    emitter: AuditEmitter


def _write_side(opened: _Opened) -> _WriteSide:
    layout, instance, settings, audit = opened.layout, opened.instance, opened.settings, opened.audit
    history = GitHistory(layout.vault_root)
    write_scope = WriteScope(
        guard=WriteGuard(),
        history=history,
        vault=layout.vault_root,
        logger=JobErrorLog(logging.getLogger("a2kay.core.writes.write_scope"), layout.runs_db),
    )
    leases = LeaseRegistry()
    emitter = AuditEmitter(
        store=audit,
        instance=instance,
        leases=leases,
        lock=MergeLock(layout.vault_root, layout.history_status_path, graph=opened.graph, schemas=lambda: opened.ontology.schemas),
        sensitivity=settings.sensitivity_on,
    )
    return _WriteSide(history, write_scope, leases, emitter)


def _entity_side(opened: _Opened, write: _WriteSide, events: ChangeEventBus) -> tuple[Retrieval, VaultEntityStore, EntityRouter]:
    layout, instance, ontology_store, graph, search, validation = (
        opened.layout,
        opened.instance,
        opened.ontology,
        opened.graph,
        opened.search,
        opened.validation,
    )
    write_scope = write.write_scope
    retrieval = Retrieval(graph=graph, search=search, indexes=IndexSet.of(layout.vault_root, ontology_store, graph, search))
    entity_store = VaultEntityStore(
        vault_root=layout.vault_root,
        ontology=ontology_store,
        validation=validation,
        graph=graph,
        instance=instance,
        search=search,
        write_scope=write_scope,
    )
    entity_router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology_store,
        validation=validation,
        graph=graph,
        instance=instance,
        search=search,
        write_scope=write_scope,
        events=events,
        store=entity_store,
        retrieval=retrieval,
    )
    return retrieval, entity_store, entity_router


def _graph_side(opened: _Opened, retrieval: Retrieval, guard: WriteGuard) -> tuple[GraphRouter, JobHealth]:
    layout, ontology_store, graph = opened.layout, opened.ontology, opened.graph
    job_health = JobHealth(layout, graph, ontology=ontology_store)
    graph_router = GraphRouter(
        graph=graph,
        validation=opened.validation,
        vault=layout.vault_root,
        retrieval=retrieval,
        jobs_dir=layout.jobs_dir,
        budget_status=lambda: job_budgets(layout),
        guard=guard,
    )
    graph_router.job_warnings = job_health.warnings
    return graph_router, job_health


def _wire_components(opened: _Opened) -> Components:
    layout, ontology_store, graph, audit, search, validation = (
        opened.layout,
        opened.ontology,
        opened.graph,
        opened.audit,
        opened.search,
        opened.validation,
    )
    write = _write_side(opened)
    history, write_scope, leases, emitter = write
    events = ChangeEventBus()
    ontology_router = OntologyRouter(
        store=ontology_store, validation=validation, constitution_path=layout.constitution_path, write_scope=write_scope
    )
    retrieval, entity_store, entity_router = _entity_side(opened, write, events)
    graph_router, job_health = _graph_side(opened, retrieval, write_scope.guard)
    feedback_store = FeedbackStore(layout=layout, audit=audit)
    admin_router = AdminRouter(
        layout=layout,
        ontology=ontology_store,
        graph=graph,
        audit=audit,
        search=search,
        events=events,
        write_scope=write_scope,
        history=history,
        validation=validation,
        store=entity_store,
        feedback=feedback_store,
        leases=leases,
    )
    meta_router = MetaRouter(
        layout=layout,
        ontology=ontology_store,
        graph=graph,
        write_scope=write_scope,
        feedback=feedback_store,
    )
    meta_router.job_warnings = job_health.warnings
    search_router = SearchRouter(
        layout=layout, ontology=ontology_store, store=search, graph=graph, retrieval=retrieval, guard=write_scope.guard
    )

    ontology_router.audit = emitter
    entity_router.audit = emitter
    graph_router.audit = emitter
    admin_router.audit = emitter
    admin_router.entities = entity_router
    admin_router.doctor_report = graph_router.lint_vault
    meta_router.audit = emitter
    search_router.audit = emitter

    return Components(
        layout=layout,
        ontology=ontology_store,
        graph=graph,
        audit=audit,
        search=search,
        retrieval=retrieval,
        events=events,
        validation=validation,
        entity_store=entity_store,
        emitter=emitter,
        write_scope=write_scope,
        history=history,
        leases=leases,
        ontology_router=ontology_router,
        entity_router=entity_router,
        graph_router=graph_router,
        admin_router=admin_router,
        meta_router=meta_router,
        search_router=search_router,
        owner=opened.owner,
        job_health=job_health,
    )


def build_components(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
) -> Components:
    layout = VaultLayout.resolve(instance, vault_root, config_root)
    if not layout.is_vault():
        msg = f"not a knowledge base: run `a2kay init` here first ({layout.vault_root})"
        raise NotAVaultError(msg, hint="run `a2kay init` in that folder", details={"vault": str(layout.vault_root)})
    require_format(layout.vault_root)
    settings = read_vault_config(layout.vault_root)
    require_storage(layout.vault_root, settings.storage)
    layout.ensure_derived()

    ontology_store = OntologyStore.for_layout(layout)
    ontology_store.load()

    stores = contextlib.ExitStack()
    with stores:
        owner = OwnerLock.acquire(layout.owner_lock, vault=layout.vault_root)
        stores.callback(owner.release)
        graph, audit, search = _open_owned_stores(layout, stores)
        graph = _first_light(layout, ontology_store, graph, search, stores)
        search.levels = graph.levels
        search.skip_kinds = frozenset(settings.embed_skip)
        if unknown := sorted(search.skip_kinds - ontology_store.schemas.keys()):
            log.warning("config.yml embed_skip names no declared kind: %s", ", ".join(unknown))
        validation = ValidationService(
            schemas=ontology_store,
            ref_resolver=graph,
            baseline_path=layout.validation_baseline,
        )

        components = _wire_components(_Opened(layout, instance, settings, ontology_store, graph, audit, search, validation, owner))
        for observer in _component_observers.get():
            observer(components)
        stores.pop_all()
        return components
