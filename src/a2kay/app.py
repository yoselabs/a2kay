"""a2kit App skeleton for a2kay.

The data plane wires five routers (ontology, entity, graph, admin, meta) onto a
single `a2kit.App` and provides shared services (ValidationService, GraphStore,
AuditStore) via DI. v0.1 keeps everything synchronous; remote MCP transport
lands in a later change.

Wiring is factored into :func:`build_components` so the job harness can build
the same routers + stores in-process (a2kay-jobs) without re-implementing the
service graph; :func:`build_app` mounts those components on an a2kit App.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import a2kit
from a2kit.config import A2kitConfig
from a2kit.packages.auth import TokenAuth

from a2kay.bootstrap.install import DEFAULT_PACK, install_bootstrap
from a2kay.core.audit_middleware import AuditEmitter
from a2kay.core.events import ChangeEventBus
from a2kay.core.layout import VaultLayout
from a2kay.core.leases import LeaseRegistry
from a2kay.core.owner_lock import open_stores_or_conflict
from a2kay.core.write_guard import WriteGuard
from a2kay.mcp_resources import register_entity_resources
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.routers.meta import MetaRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.routers.search import SearchRouter
from a2kay.services.audit_store import AuditStore
from a2kay.services.enrichers import DEFAULT_ENRICHERS
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from a2kay.services.watcher import make_fs_watcher_service


@dataclass(frozen=True)
class Components:
    """The wired a2kay service graph for one instance/vault."""

    layout: VaultLayout
    ontology: OntologyStore
    graph: GraphStore
    audit: AuditStore
    search: SearchStore
    events: ChangeEventBus
    validation: ValidationService
    emitter: AuditEmitter
    write_guard: WriteGuard
    leases: LeaseRegistry
    ontology_router: OntologyRouter
    entity_router: EntityRouter
    graph_router: GraphRouter
    admin_router: AdminRouter
    meta_router: MetaRouter
    search_router: SearchRouter

    @property
    def routers(self) -> list[a2kit.Router]:
        return [
            self.ontology_router,
            self.entity_router,
            self.graph_router,
            self.admin_router,
            self.meta_router,
            self.search_router,
        ]


def build_components(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
    pack: str | None = None,
) -> Components:
    """Scaffold the vault, open the stores, and wire the routers (no App).

    On first run, scaffolds the vault's portable ``.a2kay/`` config tree, makes
    the vault git-ready, and installs the selected ontology pack into
    ``.a2kay/{ontology,templates}/`` (ADR 0014). The pack is chosen by ``pack``,
    else ``$A2KAY_PACK``, else the neutral ``kernel`` default; ``"none"`` is a
    clean-slate init (zero kinds). Once a vault is provisioned (its ``pack.yml``
    marker exists) the pack is not re-selected — the synced ``.a2kay/`` is
    authoritative. Derived data (graph/audit DuckDBs, cache, tokens) lives outside
    the vault under ``$A2KIT_CONFIG_HOME/a2kay/<instance>/``.
    """
    layout = VaultLayout.resolve(instance, vault_root or Path.cwd(), config_root)
    layout.scaffold_config()
    layout.ensure_git_files()
    layout.ensure_derived()
    if not layout.pack_marker.exists():
        selected = pack if pack is not None else os.environ.get("A2KAY_PACK", DEFAULT_PACK)
        install_bootstrap(layout, pack=selected)

    ontology_store = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology_store.load()

    # A second process on this vault cannot open the read-write DuckDB sidecars
    # (DuckDB holds a process-exclusive lock). Translate that specific failure into a
    # typed OwnerConflictError so the serve entrypoint refuses cleanly with a clear
    # "one session at a time" message instead of an opaque -32000. Superseded by
    # connect-or-start once the local-owner bridge lands (serve-local-owner-bridge).
    graph, audit, search = open_stores_or_conflict(
        lambda: (
            GraphStore.open(layout.graph_db),
            AuditStore.open(layout.audit_db),
            SearchStore.open(layout.search_db),
        ),
        vault=layout.vault_root,
    )
    validation = ValidationService(
        schemas=ontology_store.schemas,
        ref_resolver=graph,
        baseline_path=layout.dot_a2kay / "validation-baseline.yml",
    )
    # First-light index so reads have backlinks and child-creates can resolve parents.
    # The search index is NOT built here — it lazily builds on first `search` to
    # keep cold start fast (ADR 0023 / a2kay-search design D6).
    #
    # Incremental (changed_only): the graph is persisted, so on a normal boot it already
    # matches the vault and only out-of-band-edited files (content hash changed while the
    # server was down) need reprocessing. A full re-derivation of every entity's edges on
    # every boot is O(vault) and, once the vault grew past ~250 entities, pushed cold
    # start past the MCP 30s handshake so the server could not reconnect. First-ever boot
    # (empty graph) still fully indexes, since every node is absent → "changed". A forced
    # full rebuild remains available via `admin.reindex` for corruption recovery.
    index_vault(layout.vault_root, ontology_store.schemas, graph, changed_only=True)

    emitter = AuditEmitter(store=audit, instance=instance)
    # One process-global write guard + lease registry shared across the wiring.
    # The guard serializes all writes at the single DuckDB handle (ADR-0029);
    # the registry is the live set behind the spoke's TokenAuth (job-spoke).
    write_guard = WriteGuard()
    leases = LeaseRegistry()
    # Post-commit change bus (change-events): the entity write path publishes to
    # it; under serve the job-trigger service subscribes a dispatcher.
    events = ChangeEventBus()
    ontology_router = OntologyRouter(store=ontology_store, validation=validation)
    entity_router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology_store,
        validation=validation,
        graph=graph,
        instance=instance,
        search=search,
        write_guard=write_guard,
        events=events,
        # Read-enricher pipeline registered in package code at app build
        # (surface-hardening D5/D6) — first-party only, never vault-supplied.
        enrichers=DEFAULT_ENRICHERS,
    )
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    admin_router = AdminRouter(
        layout=layout,
        ontology=ontology_store,
        graph=graph,
        audit=audit,
        search=search,
        events=events,
        write_guard=write_guard,
        validation=validation,
    )
    meta_router = MetaRouter(layout=layout, ontology=ontology_store, graph=graph, write_guard=write_guard)  # 5th of ≤6 (ADR 0015)
    search_router = SearchRouter(layout=layout, ontology=ontology_store, store=search)  # 6th of ≤6 (ADR 0023)

    # Wire the @audited emitter on each concrete router (ADR 0011).
    ontology_router.audit = emitter
    entity_router.audit = emitter
    graph_router.audit = emitter
    admin_router.audit = emitter
    meta_router.audit = emitter
    search_router.audit = emitter

    return Components(
        layout=layout,
        ontology=ontology_store,
        graph=graph,
        audit=audit,
        search=search,
        events=events,
        validation=validation,
        emitter=emitter,
        write_guard=write_guard,
        leases=leases,
        ontology_router=ontology_router,
        entity_router=entity_router,
        graph_router=graph_router,
        admin_router=admin_router,
        meta_router=meta_router,
        search_router=search_router,
    )


def build_app(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
    pack: str | None = None,
) -> a2kit.App:
    """Construct the a2kay a2kit App for `instance` over `vault_root`.

    a2kit 0.43 authors an App by **subclassing** (ADR-0028): `a2kit.App(...)`
    direct construction and `app.add_router(...)` are removed. a2kay is
    multi-instance — the routers/providers vary per (instance, vault, config) —
    so we define a fresh App subclass per call whose `routers`/`providers`
    ClassVars close over the per-call `Components`. The ClassVars must be set
    before construction because `App.__init__` composes them eagerly; the
    closure satisfies that. `routers` accepts Router *instances* (not just
    classes), which is what lets a2kay's arg-taking routers ride this path.
    """
    return app_from_components(build_components(instance, vault_root, config_root, pack=pack))


# Connect-time MCP server-instructions pitch (a2kay-server-instructions, ADR
# 0015). a2kit threads this into FastMCP's advisory `instructions`. It is
# best-effort and additive — `intro`'s own self-orienting tool description is the
# load-bearing path — so the wording stays generic (no exact section list) to
# survive `intro` evolving. Sourced from this fixed constant, NOT `.a2kay/prompt.md`
# (that file feeds intro's `copilot` section). An `A2KIT_MCP__INSTRUCTIONS` env
# value wins (env beats code, ADR 0022).
_INTRO_PITCH = (
    "This is a personal knowledge base served over a2kit. Call the `intro` verb "
    "first to learn its ontology, ID and path conventions, available skills, and "
    "active context before reading or writing."
)


def app_from_components(c: Components) -> a2kit.App:
    """Compose the a2kit App from already-wired :class:`Components`.

    Split from :func:`build_app` so a caller that needs the live
    ``LeaseRegistry`` / ``WriteGuard`` (the test harness, and the future job
    scheduler that mints leases) can build components once and construct the App
    over the *same* instances.
    """
    # Load a2kit config (env-aware: A2KIT_* incl. A2KIT_MCP__INSTRUCTIONS), then
    # supply the default connect-time pitch only when the env left it unset, so a
    # deployment override always wins (ADR 0022). Mutating after construction is
    # safe: McpConfig is a plain mutable pydantic model.
    config = A2kitConfig()
    if config.mcp.instructions is None:
        config.mcp.instructions = _INTRO_PITCH

    class _Kay(a2kit.App):
        name = "a2kay"
        routers = (
            c.ontology_router,
            c.entity_router,
            c.graph_router,
            c.admin_router,
            c.meta_router,
            c.search_router,
        )
        # No `providers` DI container: a2kay's routers take every dependency
        # through their constructors (`build_components` is the single, hand-wired
        # composition root), and no verb declares an injected param — so a2kit's DI
        # resolves nothing here. Dropping it removes the last a2kit-DI surface ahead
        # of Phase 7 and keeps the App path and the FastMCP path composing the SAME
        # wired `Components`, with zero divergence in how deps reach a verb.
        # On-serve services (a2kit ADR-0030 serve_services), run inside a2kit's one
        # `async with runtime:`; never invoked for a CLI verb.
        #  1. job-trigger: drives BOTH time triggers (schedules) and event triggers
        #     (change-bus), sharing one history handle + in-flight set. Inert unless
        #     `serve --internal-uds` bound a spoke.
        #  2. fs-watcher: watches the vault for out-of-band edits and drives
        #     `admin.reconcile` (→ index refresh + change-bus). Runs on every serve
        #     (freshness needs no spoke); reactive jobs off those edits still need
        #     the spoke via service 1.
        serve_services = (make_job_trigger_service(c), make_fs_watcher_service(c))

    app = _Kay(config=config)
    # Register the lease auth for a2kit 0.44's internal spoke (ADR-0029). Stood up
    # only when the operator runs `serve --internal-uds PATH`; the public MCP/API
    # edge auth is untouched. The registry resolver is called per request, so
    # revocation is instant and a long-lived lease never expires mid-call.
    app.auth(TokenAuth(resolve=c.leases.resolve))
    # Expose entities as readable MCP resources (kay://entity/{type}/{id} + a
    # kay://entity types index) so MCP clients can attach entity content to
    # context directly (a2kay-mcp-resources). Additive, read-only, MCP-only.
    register_entity_resources(app.mcp, vault=c.layout.vault_root, ontology=c.ontology, graph=c.graph, audit=c.emitter)
    return app
