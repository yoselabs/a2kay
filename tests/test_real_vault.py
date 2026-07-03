"""Opt-in first-light: validate the bootstrap pack against Robin's real Kay vault.

Run with `KAY_VAULT=/path/to/vault uv run pytest tests/test_real_vault.py`.
Default-skipped because it depends on a path outside the workspace and on user
data we don't ship.

IMPORTANT: this is READ-ONLY against the real vault. The bootstrap is installed
into a throwaway tmp layout (so we never scaffold `.a2kay/` into the real vault)
and only `index_vault` touches the real path — which parses files without
writing. Derived data goes to tmp and is discarded.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore

VAULT = Path(os.environ.get("KAY_VAULT", "")).expanduser() if os.environ.get("KAY_VAULT") else None
SKIP_REASON = "KAY_VAULT env var not set — opt-in real-vault check"


def _bootstrap_schemas(tmp_path: Path) -> dict:
    """Install the bootstrap into a throwaway layout and return its schemas."""
    layout = VaultLayout.resolve("kay-demo", tmp_path / "scratch-vault", tmp_path / "config")
    layout.scaffold_config()
    install_bootstrap(layout)
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    return store.schemas


@pytest.mark.skipif(VAULT is None or not VAULT.exists(), reason=SKIP_REASON)
def test_bootstrap_indexes_real_vault_without_crashing(tmp_path: Path) -> None:
    """17.1/17.2: bootstrap kinds resolve a non-trivial slice of the real vault."""
    assert VAULT is not None
    schemas = _bootstrap_schemas(tmp_path)

    with GraphStore.open(":memory:") as gs:
        stats = index_vault(VAULT, schemas, gs)
        counts = {kind: gs._conn.execute("SELECT count(*) FROM node WHERE kind = ?", [kind]).fetchone()[0] for kind in schemas}
        pending = len(gs.broken_refs())

    assert counts["project"] > 0, f"no projects detected; counts={counts}"
    assert counts["research"] > 0, f"no researches detected; counts={counts}"
    assert counts["adr"] > 0, f"no ADRs detected; counts={counts}"
    assert stats.nodes_upserted >= 100, f"unexpectedly few nodes: {stats.nodes_upserted}"
    # Pending edges are expected (future migration surface): reported, not asserted.
    print(f"\nreal-vault index: {stats.nodes_upserted} nodes, {pending} pending edges; counts={counts}")
