"""Open statements + the evidence-proposal queue (evidence-verification D1).

Two properties here are the reason this table is unlike every other table in the
graph sidecar:

* it holds only pending matches — a dismissal lives in the vault, on the statement's
  `rejected_evidence` (covered in `test_evidence_dismissal.py`);
* reads **join to `node`**, so a proposal against a statement whose `content` was
  edited (changing its hash-derived uri) retires itself with no migration.

Driven over a real indexed vault, not hand-inserted node rows: the point is that the
`basis` these queries filter on is the one the indexer actually wrote.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.graph_indexer import index_vault
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore


class _Vault:
    def __init__(self, layout: VaultLayout, store: GraphStore, ontology: OntologyStore) -> None:
        self.layout = layout
        self.store = store
        self.ontology = ontology

    def write(self, rel: str, text: str) -> Path:
        p = self.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def reindex(self) -> None:
        index_vault(self.layout.vault_root, self.ontology.schemas, self.store)

    @property
    def proposals(self) -> EvidenceProposalStore:
        return EvidenceProposalStore(self.store.connection())


def _vault(tmp_path: Path) -> _Vault:
    v = build_vault(tmp_path)
    layout, ontology = v.layout, v.ontology
    return _Vault(layout, v.graph, ontology)


def _seed(v: _Vault, *, with_evidence: bool = False) -> None:
    """A project with one statement; optionally a `documented` source supporting it."""
    evidence_line = '    evidence: ["[[acme]]"]\n' if with_evidence else ""
    v.write(
        "Projects/136-a2kay/README.md",
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n"
        "  - content: Robin's employer is Acme\n"
        '    link: "[[Robin Vale]]"\n' + evidence_line + "---\nbody\n",
    )
    if with_evidence:
        v.write(
            "Sources/acme-contract.md",
            "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nscan\n",
        )
    v.write("People/robin-vale.md", "---\ntype: person\nid: robin-vale\ntitle: Robin Vale\n---\n")
    v.reindex()


# --- open statements ---------------------------------------------------------


def test_a_statement_with_no_evidence_is_open(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _seed(v)
    opens = v.proposals.open_statements()
    assert len(opens) == 1
    assert opens[0].content == "Robin's employer is Acme"
    assert opens[0].subject_uri.endswith("/project/136")


def test_a_statement_with_resolved_evidence_is_not_open(tmp_path: Path) -> None:
    """basis is best-evidence-wins, so an evidenced statement is not a candidate."""
    v = _vault(tmp_path)
    _seed(v, with_evidence=True)
    assert v.proposals.open_statements() == []


def test_no_statements_means_no_candidates(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    v.write("Projects/136-a2kay/README.md", "---\ntype: project\nid: '136'\ntitle: a2kay\n---\n")
    v.reindex()
    assert v.proposals.open_statements() == []


# --- the proposal queue ------------------------------------------------------


def _propose(v: _Vault, stmt_uri: str, evidence_uri: str = "kay://entity/source/doc", score: float = 1.0) -> bool:
    return v.proposals.propose(
        statement_uri=stmt_uri, evidence_uri=evidence_uri, score=score, reason="graph: parent", created_at="2026-07-22T00:00:00+00:00"
    )


def test_a_proposal_round_trips(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _seed(v)
    stmt = v.proposals.open_statements()[0]
    assert _propose(v, stmt.uri, score=2.5) is True

    pending = v.proposals.pending()
    assert len(pending) == 1
    p = pending[0]
    assert p.statement_uri == stmt.uri
    assert p.evidence_uri == "kay://entity/source/doc"
    assert p.score == 2.5
    assert p.reason == "graph: parent"
    # Joined in for display, not stored on the row.
    assert p.statement_content == "Robin's employer is Acme"
    assert p.subject_uri == stmt.subject_uri
    assert v.proposals.pending_count() == 1


def test_re_proposing_the_same_pair_does_not_duplicate(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _seed(v)
    stmt = v.proposals.open_statements()[0]
    assert _propose(v, stmt.uri) is True
    assert _propose(v, stmt.uri) is False, "second propose is a no-op"
    assert v.proposals.pending_count() == 1


def test_pending_is_ordered_strongest_first(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _seed(v)
    stmt = v.proposals.open_statements()[0]
    _propose(v, stmt.uri, evidence_uri="kay://entity/source/weak", score=0.4)
    _propose(v, stmt.uri, evidence_uri="kay://entity/source/strong", score=3.0)
    assert [p.evidence_uri for p in v.proposals.pending()] == [
        "kay://entity/source/strong",
        "kay://entity/source/weak",
    ]


# --- the two load-bearing properties -----------------------------------------


def test_a_proposal_survives_reindex(tmp_path: Path) -> None:
    """Reindex sweeps derived nodes and edges; the proposal queue is NOT derived."""
    v = _vault(tmp_path)
    _seed(v)
    stmt = v.proposals.open_statements()[0]
    _propose(v, stmt.uri)
    assert v.proposals.pending_count() == 1

    v.reindex()
    assert v.proposals.pending_count() == 1, "reindex must not sweep human decisions"


def test_editing_a_statements_content_retires_its_proposals(tmp_path: Path) -> None:
    """A statement's uri is a hash of its content, so an edit is an identity change."""
    v = _vault(tmp_path)
    _seed(v)
    stmt = v.proposals.open_statements()[0]
    _propose(v, stmt.uri)
    assert v.proposals.pending_count() == 1

    v.write(
        "Projects/136-a2kay/README.md",
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n"
        "  - content: Robin's employer is Contoso\n"
        '    link: "[[Robin Vale]]"\n---\nbody\n',
    )
    v.reindex()

    assert v.proposals.pending() == [], "the orphan drops on read, no migration needed"
    assert v.proposals.pending_count() == 0
    # And the new statement is itself open, un-proposed.
    assert v.proposals.open_statements()[0].content == "Robin's employer is Contoso"


def test_a_text_citation_leaves_the_statement_open(tmp_path: Path) -> None:
    """`citations` is where a claim came from, as text — not evidence (statement-citations)."""
    v = _vault(tmp_path)
    v.write(
        "Projects/136-a2kay/README.md",
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n"
        "  - content: Homebrew taps are third-party repositories\n"
        "    citations: ['Homebrew Taps Documentation — https://docs.brew.sh/Taps']\n---\nbody\n",
    )
    v.reindex()
    assert [s.content for s in v.proposals.open_statements()] == ["Homebrew taps are third-party repositories"]
