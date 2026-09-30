"""A dismissal is written to the vault (dismissals-in-the-vault, a2kay-3ok).

The decision lives on the statement item as `rejected_evidence`, so the files are the
whole truth: a graph database rebuilt from scratch still knows what was rejected, and the
rejection travels with the statement when its `content` is edited.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import duckdb
import pytest

from a2kay.core import frontmatter_io
from a2kay.core.typed_errors import NotFoundError
from a2kay.routers.admin import AdminRouter
from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault

_NOW = "2026-09-30T00:00:00+00:00"
_ACME = "kay://entity/source/acme"
_PROJECT = "Projects/136-a2kay/README.md"


def _seed(tmp_path: Path) -> Vault:
    v = build_vault(tmp_path)

    def write(rel: str, text: str) -> None:
        p = v.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    write(
        _PROJECT,
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n"
        "  - content: Robin's employer is Acme\n"
        '    link: "[[Robin Vale]]"\n'
        "---\nbody\n",
    )
    write("People/robin-vale.md", "---\ntype: person\nid: robin-vale\ntitle: Robin Vale\n---\n")
    write("Sources/acme-contract.md", "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nscan\n")
    _reindex(v, v.graph)
    return v


def _reindex(v: Vault, graph: GraphStore) -> None:
    index_vault(v.layout.vault_root, v.ontology.schemas, graph)


def _statement(graph: GraphStore) -> str:
    (stmt,) = EvidenceProposalStore(graph.connection()).open_statements()
    return stmt.uri


def _propose(graph: GraphStore, stmt: str) -> bool:
    proposals = EvidenceProposalStore(graph.connection())
    return proposals.propose(statement_uri=stmt, evidence_uri=_ACME, score=1.0, reason="graph: parent", created_at=_NOW)


def _dismiss(v: Vault, stmt: str, evidence: str = _ACME) -> bool:
    admin = AdminRouter(layout=v.layout, ontology=v.ontology, graph=v.graph)
    return asyncio.run(admin.dismiss_evidence_proposal(statement_uri=stmt, evidence_uri=evidence)).dismissed


def _statement_item(v: Vault) -> dict[str, object]:
    (item,) = frontmatter_io.read(v.layout.vault_root / _PROJECT).frontmatter["statements"]
    return dict(item)


def test_dismissal_is_written_to_the_statement(tmp_path: Path) -> None:
    v = _seed(tmp_path)
    stmt = _statement(v.graph)
    _propose(v.graph, stmt)

    assert _dismiss(v, stmt) is True

    item = _statement_item(v)
    assert item["rejected_evidence"] == ["[[source/acme|Acme contract]]"]
    assert "evidence" not in item
    assert EvidenceProposalStore(v.graph.connection()).pending() == []


def test_a_rejected_pair_is_not_proposed_again(tmp_path: Path) -> None:
    v = _seed(tmp_path)
    stmt = _statement(v.graph)
    _propose(v.graph, stmt)
    _dismiss(v, stmt)

    assert _propose(v.graph, stmt) is False
    assert EvidenceProposalStore(v.graph.connection()).pending_count() == 0


def test_dismissal_survives_a_lost_graph_database(tmp_path: Path) -> None:
    v = _seed(tmp_path)
    stmt = _statement(v.graph)
    _propose(v.graph, stmt)
    _dismiss(v, stmt)

    fresh = GraphStore.open(tmp_path / "rebuilt.duckdb")
    _reindex(v, fresh)

    assert _propose(fresh, _statement(fresh)) is False
    assert EvidenceProposalStore(fresh.connection()).pending() == []


def test_editing_the_statement_keeps_its_rejection(tmp_path: Path) -> None:
    v = _seed(tmp_path)
    stmt = _statement(v.graph)
    _propose(v.graph, stmt)
    _dismiss(v, stmt)
    path = v.layout.vault_root / _PROJECT
    path.write_text(path.read_text(encoding="utf-8").replace("employer is Acme", "employer is Acme Ltd"), encoding="utf-8")
    _reindex(v, v.graph)

    edited = _statement(v.graph)
    assert edited != stmt
    assert _propose(v.graph, edited) is False


def test_dismissing_twice_writes_nothing(tmp_path: Path) -> None:
    v = _seed(tmp_path)
    stmt = _statement(v.graph)
    _propose(v.graph, stmt)
    _dismiss(v, stmt)
    before = (v.layout.vault_root / _PROJECT).read_bytes()

    assert _dismiss(v, stmt) is False
    assert (v.layout.vault_root / _PROJECT).read_bytes() == before


@pytest.mark.parametrize(
    ("statement", "evidence"),
    [("kay://statement/nope", _ACME), (None, "kay://entity/source/ghost"), (None, "kay://entity/project/136")],
    ids=["unknown-statement", "unknown-evidence", "not-a-statement"],
)
def test_dismissing_an_unknown_pair_is_not_found(tmp_path: Path, statement: str | None, evidence: str) -> None:
    v = _seed(tmp_path)
    stmt = statement or _statement(v.graph)
    if evidence.endswith("/project/136"):
        stmt, evidence = evidence, _ACME  # a file-backed entity is not a statement
    before = (v.layout.vault_root / _PROJECT).read_bytes()

    with pytest.raises(NotFoundError):
        _dismiss(v, stmt, evidence)
    assert (v.layout.vault_root / _PROJECT).read_bytes() == before


def test_schema_v16_drops_the_status_column_and_keeps_pending_rows(tmp_path: Path) -> None:
    db = tmp_path / "old.duckdb"
    GraphStore.open(db).close()
    conn = duckdb.connect(str(db))
    conn.execute("DROP TABLE evidence_proposal")
    conn.execute(
        "CREATE TABLE evidence_proposal (statement_uri TEXT NOT NULL, evidence_uri TEXT NOT NULL, score REAL NOT NULL DEFAULT 0.0,"
        " reason TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL DEFAULT '',"
        " UNIQUE (statement_uri, evidence_uri))"
    )
    conn.execute("CREATE INDEX evidence_proposal_by_status ON evidence_proposal(status)")
    conn.execute("INSERT INTO evidence_proposal VALUES ('s1', 'e1', 2.0, 'r', 'pending', 't'), ('s2', 'e2', 1.0, 'r', 'dismissed', 't')")
    conn.execute("UPDATE schema_meta SET schema_version = 15")
    conn.close()

    with GraphStore.open(db) as store:
        cols = {r[1] for r in store.connection().execute("PRAGMA table_info('evidence_proposal')").fetchall()}
        rows = store.connection().execute("SELECT statement_uri, evidence_uri, score FROM evidence_proposal").fetchall()

    assert "status" not in cols
    assert rows == [("s1", "e1", 2.0)]
