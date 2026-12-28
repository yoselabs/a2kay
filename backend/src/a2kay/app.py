"""The a2kay composition root.

:func:`build_components` wires the six routers (ontology, entity, graph, admin,
meta, search) and their shared services (ValidationService, GraphStore, AuditStore,
SearchStore) into one :class:`Components` graph for an instance/vault — the single
place stores are opened and deps are hand-injected through router constructors.

The serve path (:mod:`a2kay.serve`), the CLI (:mod:`a2kay.cli.verbs`), and the job
harness all compose off this one `Components`; there is no framework App.
"""

from __future__ import annotations

import contextlib
import logging
import os
import sqlite3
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
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.reconciler import reconcile
from a2kay.services.search.index import SearchStore
from a2kay.services.search.retrieval import Retrieval
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.vault.vault_config import VaultConfig
    from a2kay.routers._base import Router

log = logging.getLogger(__name__)


#: Every router, in the order the CLI lists them. The CLI builds its commands from these
#: classes without opening a vault (cli-through-the-server).
ROUTER_TYPES = (OntologyRouter, EntityRouter, GraphRouter, AdminRouter, MetaRouter, SearchRouter)


@dataclass(frozen=True)
class Components:
    """The wired a2kay service graph for one instance/vault."""

    layout: VaultLayout
    ontology: OntologyStore
    graph: GraphStore
    audit: AuditStore
    search: SearchStore
    #: The one metadata read path, shared by the graph and search routers and the
    #: serve search-warm service — one search-build decision between them.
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
    #: This process's hold on the one-owner lock (serve-single-owner), released by `close`.
    owner: OwnerLock

    @property
    def routers(self) -> list[Router]:
        """The routers, in :data:`ROUTER_TYPES` order."""
        return [
            self.ontology_router,
            self.entity_router,
            self.graph_router,
            self.admin_router,
            self.meta_router,
            self.search_router,
        ]

    def close(self) -> None:
        """Close the three sidecars in reverse open order, then let go of the owner lock.

        Every store's ``close`` is idempotent, and so is the lock's ``release``, so calling
        this twice is safe. Each is closed inside its own ``suppress`` because a failure to
        close one must not strand the others — the whole point of this method is that
        nothing is left open.
        """
        for store in (self.search, self.audit, self.graph):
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
    """Make a folder a vault, or re-assert an existing one's config tree and git files (`a2kay init`).

    Writes the portable ``.a2kay/`` config tree, the ``.gitignore`` managed region and
    ``.gitattributes``, and installs the selected ontology plugin into
    ``.a2kay/ontology/`` (ADR 0014), whose ``plugin.yml`` marks the folder as a
    vault. The plugin is chosen by ``plugin``, else ``$A2KAY_PLUGIN``, else the neutral ``kernel``
    default; ``"none"`` is a clean slate (zero kinds). A new vault gets no job: a2kay's own run from its
    package (ADR 0080). Idempotent: an existing vault gets
    only what is missing and a refreshed managed region; its plugin is never re-selected. Runs
    no git command (init-only-vaults D3, D7). Init is greenfield: an older vault is brought up to date by
    ``a2kay migrate`` (:mod:`a2kay_migrations`), which core never imports.
    """
    layout = VaultLayout.resolve(instance, vault_root, config_root)
    if not layout.is_vault() and (service := sync_service(layout.vault_root, Path.home())) is not None:
        # A new vault keeps its history in git, and git does not belong in a synced folder. Synced-folder storage is
        # designed but not built (a2kay-fmj1.5), so there is no mode to pick instead.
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
        # Only a new vault is stamped: an existing one without the record is older, and `a2kay migrate` stamps it (ADR 0051).
        write_format(layout.vault_root)
    return layout


def _open_owned_stores(layout: VaultLayout, stores: contextlib.ExitStack) -> tuple[GraphStore, AuditStore, SearchStore]:
    """Prepare and open the derived stores — only ever with the owner lock held.

    Each handle is pushed on ``stores``, so a failure part-way strands none of them.
    """
    # A store damaged while serving was marked; set it aside before opening it, so it is
    # rebuilt from the vault (derived_store). A file SQLite cannot read at all (not a
    # database, a corrupt header) would fail the open below; it is derived, so it is set
    # aside too and rebuilt (sqlite-search D7, sqlite-graph-and-logs D5).
    for derived in (layout.graph_db, layout.search_db, layout.embed_cache):
        prepare(derived)
    graph = stores.enter_context(contextlib.closing(GraphStore.open(layout.graph_db)))
    audit = stores.enter_context(contextlib.closing(AuditStore.open(layout.audit_log)))
    search = stores.enter_context(contextlib.closing(SearchStore.open(layout.search_db, cache=layout.embed_cache)))
    return graph, audit, search


def _first_light(
    layout: VaultLayout, ontology: OntologyStore, graph: GraphStore, search: SearchStore, stores: contextlib.ExitStack
) -> GraphStore:
    """Bring the owner's graph up to the vault; returns the graph to use from here on.

    First-light index so reads have backlinks and child-creates can resolve parents. The
    search index is NOT built here, to keep cold start fast: under `serve` the search-warm
    service builds it in the background, and otherwise the first `search` builds it —
    lexically, without the embedding model (search-cold-start).

    Incremental (changed_only): the graph is persisted, so on a normal boot it already
    matches the vault and only out-of-band-edited files (content hash changed while the
    server was down) need reprocessing. A full re-derivation of every entity's edges on
    every boot is O(vault) and, once the vault grew past ~250 entities, pushed cold start
    past the MCP 30s handshake so the server could not reconnect. First-ever boot (empty
    graph) still fully indexes, since every node is absent → "changed". A forced full
    rebuild remains available via `admin.reindex` for corruption recovery.

    The catch-up is a reconcile through every derived model, not a graph-only pass: a
    file edited or deleted while no server ran must reach search too. A graph-only pass
    refreshed the node's hash, so every later reconcile saw nothing to do and the file's
    search chunks stayed stale until a full rebuild. A search never built is left to its
    first build, which reads the whole vault anyway.
    """
    try:
        indexes = IndexSet.of(layout.vault_root, ontology, graph, search if search.is_built() else None)
        reconcile(layout.vault_root, ontology.schemas, graph, indexes)
    except (sqlite3.DatabaseError, DerivedStoreDamagedError) as exc:
        # The graph file is damaged (corrupt, not a database; never busy). It is derived:
        # set it aside and index the whole vault into a fresh one. Damage met inside the
        # refresh arrives as the index's typed error, naming the store; damaged search
        # stays marked and is set aside by the next start.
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
    """The write scope, the job lease registry and the audit emitter, wired over the vault's history."""
    layout, instance, settings, audit = opened.layout, opened.instance, opened.settings, opened.audit
    # One process-global write guard + lease registry shared across the wiring.
    # The guard serializes all writes at the one set of store handles (ADR-0029);
    # the registry is the live set behind the spoke's TokenAuth (job-spoke), and the
    # audit emitter resolves a job's calls to the job through it.
    # One write scope over that guard: every vault write runs in it, and it commits
    # what each write touched to the vault's own git history (server-owned-history).
    history = GitHistory(layout.vault_root)
    write_scope = WriteScope(guard=WriteGuard(), history=history, vault=layout.vault_root)
    leases = LeaseRegistry()
    # While a merge of the remote waits on a person, every verb refuses (D34); the
    # emitter runs before each verb, so it holds the lock.
    emitter = AuditEmitter(
        store=audit,
        instance=instance,
        leases=leases,
        lock=MergeLock(layout.vault_root, layout.history_status_path),
        sensitivity=settings.sensitivity_on,
    )
    return _WriteSide(history, write_scope, leases, emitter)


def _entity_side(opened: _Opened, write: _WriteSide, events: ChangeEventBus) -> tuple[Retrieval, VaultEntityStore, EntityRouter]:
    """The one retrieval and the one entity store, shared, and the entity router over them."""
    layout, instance, ontology_store, graph, search, validation = (
        opened.layout,
        opened.instance,
        opened.ontology,
        opened.graph,
        opened.search,
        opened.validation,
    )
    write_scope = write.write_scope
    # One Retrieval, shared. The metadata read path is a single thing — the graph and
    # search routers asking the same index, with one cursor encoding and one
    # search-build decision between them — so it is composed here like every other
    # shared handle.
    retrieval = Retrieval(graph=graph, search=search, indexes=IndexSet.of(layout.vault_root, ontology_store, graph, search))
    # One EntityStore, shared. Documents and every write go through it, and it owns
    # the write guard's critical section — so a second one would be a second writer
    # and a second index refresher.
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
        # Read-enricher pipeline registered in package code at app build
        # (surface-hardening D5/D6) — first-party only, never vault-supplied.
    )
    return retrieval, entity_store, entity_router


def _wire_components(opened: _Opened) -> Components:
    """The routers wired over the opened stores: one retrieval, one entity store, one write scope, one emitter."""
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
    # Post-commit change bus (change-events): the entity write path publishes to
    # it; under serve the job-trigger service subscribes a dispatcher.
    events = ChangeEventBus()
    ontology_router = OntologyRouter(
        store=ontology_store, validation=validation, constitution_path=layout.constitution_path, write_scope=write_scope
    )
    retrieval, entity_store, entity_router = _entity_side(opened, write, events)
    graph_router = GraphRouter(
        graph=graph,
        validation=validation,
        vault=layout.vault_root,
        retrieval=retrieval,
        jobs_dir=layout.jobs_dir,
        budget_status=lambda: job_budgets(layout),
        guard=write_scope.guard,
    )
    # Feedback sink (feedback-loop): reads a recent window of the audit log at write
    # time and persists indexer-skipped markdown under `.a2kay/feedback/`.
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
        layout=layout, ontology=ontology_store, graph=graph, write_scope=write_scope, feedback=feedback_store
    )  # 5th of ≤6 (ADR 0015)
    search_router = SearchRouter(
        layout=layout, ontology=ontology_store, store=search, graph=graph, retrieval=retrieval, guard=write_scope.guard
    )  # 6th of ≤6 (ADR 0023)

    # Wire the @audited emitter on each concrete router (ADR 0011).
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
    )


def build_components(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
) -> Components:
    """Open an existing vault: the stores, and the routers wired over them (no App).

    Refuses a folder that is not a vault (:class:`NotAVaultError`) before touching it, and
    writes nothing into a vault it opens: only :func:`init_vault` creates or refreshes vault
    files (init-only-vaults D2, D3). Derived data (graph, search, audit, run history, the
    owner lock, cache, tokens) lives outside the vault under
    ``$A2KAY_CONFIG_HOME/a2kay/<instance>/``.

    This process becomes the vault's owner, or :class:`OwnerConflictError` says another
    process is (the CLI then calls that server instead: cli-through-the-server).
    """
    layout = VaultLayout.resolve(instance, vault_root, config_root)
    if not layout.is_vault():
        msg = f"not a knowledge base: run `a2kay init` here first ({layout.vault_root})"
        raise NotAVaultError(msg, hint="run `a2kay init` in that folder", details={"vault": str(layout.vault_root)})
    require_format(layout.vault_root)
    settings = read_vault_config(layout.vault_root)  # the vault's own settings, read once, at start
    require_storage(layout.vault_root, settings.storage)
    layout.ensure_derived()

    ontology_store = OntologyStore.for_layout(layout)
    ontology_store.load()

    # Everything below is staged on an ExitStack so a failure part-way through strands
    # nothing: not the owner lock (a held lock would refuse the NEXT serve on this vault as
    # an owner conflict — a misleading error for what was really, say, a SearchStore
    # problem), and not a store handle. The stack covers every step that can still raise
    # (notably `index_vault`, which walks the whole vault) and is disarmed with `pop_all`
    # only once `Components` exists to own them. From there `Components.close` releases.
    stores = contextlib.ExitStack()
    with stores:
        # The one-owner rule (serve-single-owner): taken before any derived file is
        # touched, so a second process refuses with OwnerConflictError — the serve
        # entrypoint's clean "one session at a time" message, never an opaque -32000.
        # Clients normally never reach this: the local-owner bridge (a2kay.owner)
        # connects them to the running serve.
        owner = OwnerLock.acquire(layout.owner_lock, vault=layout.vault_root)
        stores.callback(owner.release)
        graph, audit, search = _open_owned_stores(layout, stores)
        graph = _first_light(layout, ontology_store, graph, search, stores)
        # A chunk's sensitivity is its entity's effective level, which the graph derives
        # (entity-sensitivity D4).
        search.levels = graph.levels
        # Kinds the owner chose not to embed (ADR 0073 clause 4): lexical only, and not a gap in `semantic`.
        search.skip_kinds = frozenset(settings.embed_skip)
        if unknown := sorted(search.skip_kinds - ontology_store.schemas.keys()):
            log.warning("config.yml embed_skip names no declared kind: %s", ", ".join(unknown))
        validation = ValidationService(
            schemas=ontology_store,
            ref_resolver=graph,
            baseline_path=layout.validation_baseline,
        )

        components = _wire_components(_Opened(layout, instance, settings, ontology_store, graph, audit, search, validation, owner))
        # Components now owns the handles; releasing them is `Components.close`.
        stores.pop_all()
        return components
