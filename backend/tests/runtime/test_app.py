from __future__ import annotations

import asyncio
import sqlite3
import threading
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from a2kay.app import build_components
from a2kay.services.audit.store import AuditStore
from a2kay.services.graph.store import GraphStore
from a2kay.services.history.watcher import make_fs_watcher_service
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def test_init_scaffolds_a_git_ready_vault(tmp_path: Path) -> None:
    init_and_build(instance="kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    vault = tmp_path / "vault"
    assert (vault / ".a2kay" / "ontology" / "project.yml").exists()
    assert (vault / ".a2kay" / "prompt.md").exists()
    assert (vault / ".gitignore").exists()
    assert (vault / ".gitattributes").exists()


def test_validation_service_is_shared_across_routers(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    assert isinstance(c.validation, ValidationService)
    assert c.entity_store._validation is c.validation
    assert c.graph_router._validation is c.validation


def test_on_serve_services_are_the_job_trigger_then_fs_watcher(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    services = (make_job_trigger_service(c), make_fs_watcher_service(c))
    assert len(services) == 2

    asyncio.run(services[0](SimpleNamespace(internal_url=None, transport="http")))


def test_entity_router_publishes_to_the_components_change_bus(tmp_path: Path) -> None:
    components = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    seen: list[str] = []
    components.events.subscribe(lambda e: seen.append(e.op))

    asyncio.run(components.entity_router.create(type_="project", id_="1", title="P1", body="Notes.\n"))

    assert seen == ["created"]


def _is_closed(store: GraphStore | AuditStore | SearchStore) -> bool:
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
    c = init_and_build(instance="kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert not _is_closed(c.graph), "sanity: the store should be open before close()"

    c.close()
    for store in (c.graph, c.audit, c.search):
        assert _is_closed(store), f"{type(store).__name__} still holds an open connection"

    c.close()


def test_close_stops_the_apps_audit_watcher(tmp_path: Path) -> None:
    before = set(threading.enumerate())
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    try:
        asyncio.run(c.meta_router.intro())
        watchers = [t for t in threading.enumerate() if t.name == "audit-watch" and t not in before]
        assert len(watchers) == 1
        c.close()
        assert c.audit.closed
        assert all(not t.is_alive() for t in watchers)
    finally:
        c.close()


def test_a_failed_store_open_strands_no_handle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[GraphStore | AuditStore] = []
    real_graph_open, real_audit_open = GraphStore.open, AuditStore.open

    def _spy_graph(path: Path | str) -> GraphStore:
        store = real_graph_open(path)
        opened.append(store)
        return store

    def _spy_audit(path: Path | str) -> AuditStore:
        store = real_audit_open(path)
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


def test_a_search_file_that_is_not_a_database_is_set_aside_on_start(tmp_path: Path) -> None:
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
