"""Opt-in first-light: validate the bootstrap plugin against Robin's real Kay vault.

Run with `KAY_VAULT=/path/to/vault uv run pytest tests/test_real_vault.py`.
Default-skipped because it depends on a path outside the workspace and on user
data we don't ship.

IMPORTANT: this is READ-ONLY against the real vault. The bootstrap is installed
into a throwaway tmp layout (so we never scaffold `.a2kay/` into the real vault)
and only `index_vault` touches the real path — which parses files without
writing. Derived data goes to tmp and is discarded.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from a2kay.core.vault.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from tests._helpers import as_int, one_row
from tests._vault import install_plugin

VAULT = Path(os.environ.get("KAY_VAULT", "")).expanduser() if os.environ.get("KAY_VAULT") else None
SKIP_REASON = "KAY_VAULT env var not set — opt-in real-vault check"


def _bootstrap_store(tmp_path: Path) -> OntologyStore:
    """Install the bootstrap into a throwaway layout and return its loaded store."""
    layout = VaultLayout.resolve("kay-demo", tmp_path / "scratch-vault", tmp_path / "config")
    layout.scaffold_config()
    install_plugin(layout, plugin="numbered")
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    return store


def _bootstrap_schemas(tmp_path: Path) -> dict:
    """The bootstrap schemas from a throwaway layout (index-only smoke)."""
    return _bootstrap_store(tmp_path).schemas


@pytest.mark.skipif(VAULT is None or not VAULT.exists(), reason=SKIP_REASON)
def test_bootstrap_indexes_real_vault_without_crashing(tmp_path: Path) -> None:
    """17.1/17.2: bootstrap types resolve a non-trivial slice of the real vault."""
    assert VAULT is not None
    schemas = _bootstrap_schemas(tmp_path)

    with GraphStore.open(":memory:") as gs:
        stats = index_vault(VAULT, schemas, gs)
        counts = {t: as_int(one_row(gs._conn, "SELECT count(*) FROM node WHERE type = ?", [t])[0]) for t in schemas}
        pending = len(gs.broken_refs())

    assert counts["project"] > 0, f"no projects detected; counts={counts}"
    assert counts["research"] > 0, f"no researches detected; counts={counts}"
    assert counts["decision"] > 0, f"no ADRs detected; counts={counts}"
    assert stats.nodes_upserted >= 100, f"unexpectedly few nodes: {stats.nodes_upserted}"
    # Pending edges are expected (future migration surface): reported, not asserted.
    print(f"\nreal-vault index: {stats.nodes_upserted} nodes, {pending} pending edges; counts={counts}")


@pytest.mark.skipif(VAULT is None or not VAULT.exists(), reason=SKIP_REASON)
def test_read_real_entity_carries_meta_envelope_read_only(tmp_path: Path) -> None:
    """5.2: read a known real entity read-only; the `meta` envelope is present and
    node/edge counts are unchanged by the read (reads never mutate the graph).

    READ-ONLY: `.a2kay/` is never scaffolded into the real vault — the ontology
    comes from a throwaway tmp bootstrap, the graph is in-memory, and `read` only
    parses on-disk files. No write path is exercised.
    """
    assert VAULT is not None
    store = _bootstrap_store(tmp_path)
    schemas = store.schemas
    with GraphStore.open(":memory:") as gs:
        index_vault(VAULT, schemas, gs)
        nodes_before = one_row(gs._conn, "SELECT count(*) FROM node")[0]
        edges_before = one_row(gs._conn, "SELECT count(*) FROM edge")[0]
        # Pick any indexed entity as the known read target.
        row = gs._conn.execute("SELECT type, id FROM node LIMIT 1").fetchone()
        assert row is not None, "real vault indexed no nodes"
        type_, id_ = row
        validation = ValidationService(schemas=schemas, ref_resolver=gs)
        router = EntityRouter(vault_root=VAULT, ontology=store, validation=validation, graph=gs, instance="kay-demo")
        read = asyncio.run(router.read(ref=f"{type_}/{id_}"))
        assert read.meta.version, "read response must carry a meta envelope with its version"
        nodes_after = one_row(gs._conn, "SELECT count(*) FROM node")[0]
        edges_after = one_row(gs._conn, "SELECT count(*) FROM edge")[0]
    assert (nodes_before, edges_before) == (nodes_after, edges_after), "read must not mutate the graph"
    meta_keys = sorted(read.meta.model_dump(exclude_none=True))
    print(f"\nreal-vault read: ({type_}/{id_}) meta_keys={meta_keys} nodes={nodes_after} edges={edges_after}")
