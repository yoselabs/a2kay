from __future__ import annotations

import asyncio
import sqlite3
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from a2kay.app import build_components
from a2kay.core.sensitivity import FULL
from a2kay.core.write_guard import WriteGuard
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from a2kay.services.watcher import make_fs_watcher_service
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def test_init_scaffolds_a_git_ready_vault(tmp_path: Path) -> None:
    """ADR 0014/0017: `a2kay init` makes the vault git-ready with `.a2kay/` (init-only-vaults D2)."""
    init_and_build(instance="kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    vault = tmp_path / "vault"
    assert (vault / ".a2kay" / "ontology" / "project.yml").exists()
    assert (vault / ".a2kay" / "prompt.md").exists()
    assert (vault / ".gitignore").exists()
    assert (vault / ".gitattributes").exists()


def test_validation_service_is_shared_across_routers(tmp_path: Path) -> None:
    """Spec: EntityRouter and GraphRouter MUST receive the same ValidationService.

    The instance is shared by **constructor injection** from the single composition
    root (`build_components`), not by an a2kit DI container — the App no longer
    declares `providers` (sunset Phase 3.3). This pins the real sharing invariant:
    both routers, and `Components.validation`, are the one identical object.
    """
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    assert isinstance(c.validation, ValidationService)
    assert c.entity_store._validation is c.validation
    assert c.graph_router._validation is c.validation


def test_on_serve_services_are_the_job_trigger_then_fs_watcher(tmp_path: Path) -> None:
    """job-scheduler/change-events/fs-watcher: the serve path runs two services (ADR-0030).

    The serve path (a2kay.serve) runs them inside its FastMCP lifespan; a CLI verb
    never does. Two are built from the components: the job-trigger service (inert
    without a spoke) and the fs-watcher. We prove the first is inert by driving it
    with a no-spoke ServeContext stand-in — it must return at once without firing.
    """
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    services = (make_job_trigger_service(c), make_fs_watcher_service(c))
    assert len(services) == 2

    # internal_url=None → the job-trigger service returns immediately (inert).
    asyncio.run(services[0](SimpleNamespace(internal_url=None, transport="http")))


def test_entity_router_publishes_to_the_components_change_bus(tmp_path: Path) -> None:
    """change-events: build_components wires the EntityRouter to c.events.

    Proven behaviorally — a write through the wired router reaches a subscriber on
    the same `c.events` bus.
    """
    components = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    seen: list[str] = []
    components.events.subscribe(lambda e: seen.append(e.op))

    asyncio.run(components.entity_router.create(type_="project", id_="1", title="P1"))

    assert seen == ["created"]


def _is_closed(store: GraphStore | AuditStore | SearchStore) -> bool:
    """True if `store`'s SQLite connections (the audit log: its file) have been closed.

    There is no public predicate for this, and a second open of the same file succeeds
    regardless — so re-building is NOT evidence of release. Executing on a closed
    connection raising `ProgrammingError` is the only signal available. The search store
    holds a writer handle as well.
    """
    if isinstance(store, AuditStore):
        return store.closed
    conns = [store._conn, *([store._writer] if isinstance(store, SearchStore) else [])]
    closed = []
    for conn in conns:
        try:
            conn.execute("SELECT 1")
        except sqlite3.ProgrammingError:
            closed.append(True)
        else:
            closed.append(False)
    return all(closed)


def test_close_releases_every_sidecar_handle(tmp_path: Path) -> None:
    """`Components.close` closes all three sidecars, and is idempotent.

    `close` also releases the owner lock, so a Components nobody closes keeps a second
    `a2kay serve` on the same vault refused for the life of this one. Closing twice must
    stay safe — teardown runs from a `finally` that cannot know what already ran.
    """
    c = init_and_build(instance="kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert not _is_closed(c.graph), "sanity: the store should be open before close()"

    c.close()
    for store in (c.graph, c.audit, c.search):
        assert _is_closed(store), f"{type(store).__name__} still holds an open connection"

    c.close()  # idempotent


def test_a_failed_store_open_strands_no_handle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failure part-way through the three opens leaks none of the earlier handles.

    The opens used to run as a bare tuple, so a `SearchStore.open` failure left
    `GraphStore` and `AuditStore` open for the life of the process. The symptom was
    remote from the cause: the *next* `a2kay serve` on that vault refused as an owner
    conflict, pointing at nothing in particular.
    """
    opened: list[GraphStore | AuditStore] = []
    real_graph_open, real_audit_open = GraphStore.open, AuditStore.open

    def _spy_graph(path: Path | str) -> GraphStore:
        store = real_graph_open(path)
        opened.append(store)
        return store

    def _spy_audit(path: Path | str, *, read_only: bool = False) -> AuditStore:
        store = real_audit_open(path, read_only=read_only)
        opened.append(store)
        return store

    def _boom(path: Path | str, **_kwargs: object) -> SearchStore:
        msg = "search store refused to open"
        raise RuntimeError(msg)

    monkeypatch.setattr(GraphStore, "open", _spy_graph)
    monkeypatch.setattr(AuditStore, "open", _spy_audit)
    monkeypatch.setattr(SearchStore, "open", _boom)

    with pytest.raises(RuntimeError, match="search store refused to open"):
        init_and_build(instance="kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    assert len(opened) == 2, "expected graph + audit to have opened before the failure"
    for store in opened:
        assert _is_closed(store), f"{type(store).__name__} was stranded open"


# --- sqlite-search: the search file at start --------------------------------------


def test_first_start_deletes_every_file_no_store_can_read(tmp_path: Path) -> None:
    """store-lifecycle "First start after the upgrade"; DuckDB leftovers of every kind go."""
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    asyncio.run(c.entity_router.create(type_="project", id_="1", title="Zephyrine rollout"))
    c.close()
    derived = tmp_path / "config" / "a2kay" / "kay-test"
    old = [
        derived / name
        for name in (
            "graph.duckdb",
            "graph.duckdb.wal",
            "search.duckdb.rebuild",
            "audit.duckdb.migrated",
            "runs.duckdb",
            "graph.duckdb.corrupt-20260101T000000Z",
            "audit.sqlite",
            "audit.sqlite-wal",
        )
    ]
    kept = derived / "graph.sqlite.corrupt-20260101T000000Z"
    for path in (*old, kept):
        path.write_bytes(b"fictional old store")

    c = build_components("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert [p.name for p in old if p.exists()] == []
    assert kept.exists()
    assert c.graph.get_node("kay://entity/project/1") is not None
    asyncio.run(c.retrieval.ensure_search(WriteGuard()))
    assert [h.node_uri for h in c.retrieval.search("zephyrine", visibility=FULL).hits] == ["kay://entity/project/1"]
    c.close()


def test_a_search_file_that_is_not_a_database_is_set_aside_on_start(tmp_path: Path) -> None:
    """graph-index "A corrupt search file on start is set aside"."""
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    c.close()
    derived = tmp_path / "config" / "a2kay" / "kay-test"
    for name in ("search.sqlite", "search.sqlite-wal", "search.sqlite-shm"):
        (derived / name).unlink(missing_ok=True)
    (derived / "search.sqlite").write_bytes(b"not a database, a fictional ledger " * 200)

    c = build_components("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert c.search is not None
    assert c.search.is_built() is False
    assert len(list(derived.glob("search.sqlite.corrupt-*"))) == 1
    c.close()
