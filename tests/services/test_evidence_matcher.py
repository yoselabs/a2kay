"""Matching a document to the open statements it might support (evidence-verification D2).

The two passes exist for different failures. **Graph-local** reads no text, so it works
the instant a document is filed, before any projection has run. **Search** has no
structural prior, so it is the only thing that can see a contract dropped into the inbox
that links to nothing — which is precisely what the drop-folder sweep produces.

Graph always outranks search: a structural connection is a stronger signal of relevance
than word overlap.

Whatever matches, nothing is attached. D3 is asserted directly here — the vault file and
the derived `basis` must both be untouched after a run.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.routers.admin import AdminRouter
from a2kay.services.evidence_matcher import match_evidence
from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.graph_indexer import index_vault
from a2kay.services.search.index import SearchStore
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore

_NOW = "2026-07-22T00:00:00+00:00"


class _Vault:
    def __init__(self, layout: VaultLayout, graph: GraphStore, ontology: OntologyStore) -> None:
        self.layout = layout
        self.graph = graph
        self.ontology = ontology
        self._search: SearchStore | None = None

    def write(self, rel: str, text: str) -> Path:
        p = self.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def reindex(self) -> None:
        index_vault(self.layout.vault_root, self.ontology.schemas, self.graph)

    def search(self) -> SearchStore:
        """Build the FTS index lazily — most tests exercise the graph pass alone."""
        if self._search is None:
            store = SearchStore.open(self.layout.search_db)
            store.build(self.layout.vault_root, self.ontology.schemas)
            self._search = store
        return self._search

    def match(self, evidence_uri: str, *, with_search: bool = False):
        return match_evidence(
            evidence_uri=evidence_uri,
            graph=self.graph,
            proposals=EvidenceProposalStore(self.graph.connection()),
            search=self.search() if with_search else None,
            now_iso=_NOW,
        )


def _vault(tmp_path: Path) -> _Vault:
    v = build_vault(tmp_path)
    layout, ontology = v.layout, v.ontology
    return _Vault(layout, v.graph, ontology)


def _project_with_statement(v: _Vault, content: str = "Robin's employer is Acme") -> None:
    v.write(
        "Projects/136-a2kay/README.md",
        f"---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n  - content: {content}\n---\nbody\n",
    )


# --- the graph pass ----------------------------------------------------------


def test_a_document_nested_under_the_subject_matches_with_no_text(tmp_path: Path) -> None:
    """The parent case, and the proof the graph pass needs no body at all."""
    v = _vault(tmp_path)
    _project_with_statement(v)
    # An artifact inside the project's folder is contained_in it.
    v.write(
        "Projects/136-a2kay/artifacts/contract.md",
        "---\ntype: artifact\nid: contract\ntitle: Contract\nparent: '136'\n---\n",
    )
    v.reindex()

    out = v.match("kay://entity/artifact/contract")
    assert len(out) == 1
    assert out[0].reason == "graph: on the document's parent"
    assert out[0].score > 100.0


def test_a_document_linking_to_the_subject_matches(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _project_with_statement(v)
    v.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nSee [[a2kay]].\n",
    )
    v.reindex()

    out = v.match("kay://entity/source/acme")
    assert len(out) == 1
    assert "links to" in out[0].reason


def test_a_document_the_subject_links_to_matches(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    v.write(
        "Projects/136-a2kay/README.md",
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n  - content: Robin's employer is Acme\n---\nSee [[Acme contract]].\n",
    )
    v.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nscan\n",
    )
    v.reindex()

    out = v.match("kay://entity/source/acme")
    assert len(out) == 1
    assert "links to the document" in out[0].reason


def test_an_unrelated_document_matches_nothing(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _project_with_statement(v)
    v.write("Sources/other-doc.md", "---\ntype: source\nid: other\ntitle: Other\n---\nnothing relevant\n")
    v.reindex()
    assert v.match("kay://entity/source/other") == []


def test_an_evidenced_statement_is_never_proposed_against(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    v.write(
        "Projects/136-a2kay/README.md",
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n"
        '  - content: Robin\'s employer is Acme\n    evidence: ["[[acme]]"]\n---\nbody\n',
    )
    v.write("Sources/acme-contract.md", "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nscan\n")
    v.write(
        "Projects/136-a2kay/artifacts/other.md",
        "---\ntype: artifact\nid: other\ntitle: Other\nparent: '136'\n---\n",
    )
    v.reindex()
    assert v.match("kay://entity/artifact/other") == [], "the statement is closed, not open"


# --- the search pass ---------------------------------------------------------


def test_an_unlinked_document_still_matches_on_its_text(tmp_path: Path) -> None:
    """The motivating case: a file dropped into the inbox, linked to nothing."""
    v = _vault(tmp_path)
    _project_with_statement(v, content="Zarquon retention clause applies")
    v.write(
        "Sources/dropped-file.md",
        "---\ntype: source\nid: dropped\ntitle: Dropped\n---\nThis agreement contains a Zarquon retention clause.\n",
    )
    v.reindex()

    assert v.match("kay://entity/source/dropped") == [], "no structural connection exists"

    out = v.match("kay://entity/source/dropped", with_search=True)
    assert len(out) == 1
    assert out[0].reason.startswith("search:")


def test_the_search_pass_queries_once_per_document_not_once_per_statement(tmp_path: Path) -> None:
    """The 2026-09-12 CPU bug: the pass cost one FTS query per OPEN STATEMENT, and the
    backstop runs it for every document — O(documents x statements) queries per sweep.
    At 614 ms per query over a real vault one sweep never finished, so serve held two
    cores indefinitely. The query now goes the other way: once, with the document's
    text, against statement chunks.
    """
    v = _vault(tmp_path)
    statements = "\n".join(f"  - content: Claim {i} concerns the Zarquon retention clause" for i in range(12))
    v.write(
        "Projects/136-a2kay/README.md",
        f"---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n{statements}\n---\nbody\n",
    )
    v.write(
        "Sources/dropped-file.md",
        "---\ntype: source\nid: dropped\ntitle: Dropped\n---\nThis agreement contains a Zarquon retention clause.\n",
    )
    v.reindex()

    search = v.search()
    queries: list[str] = []
    inner = search.lex

    def counting_lex(query: str, n: int, **kwargs: object) -> object:
        queries.append(query)
        return inner(query, n, **kwargs)  # type: ignore[arg-type]

    search.lex = counting_lex  # type: ignore[method-assign]
    v.match("kay://entity/source/dropped", with_search=True)
    assert len(queries) == 1, f"one query per document, got {len(queries)} for 12 open statements"


def test_graph_matches_outrank_search_matches(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    # One statement reachable structurally, another only by text.
    v.write(
        "Projects/136-a2kay/README.md",
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n  - content: structural subject claim\n---\nbody\n",
    )
    v.write(
        "Projects/200-other/README.md",
        "---\ntype: project\nid: '200'\ntitle: other\nstatements:\n  - content: Zarquon retention clause applies\n---\nbody\n",
    )
    v.write(
        "Projects/136-a2kay/artifacts/contract.md",
        "---\ntype: artifact\nid: contract\ntitle: Contract\nparent: '136'\n---\nA Zarquon retention clause is included.\n",
    )
    v.reindex()

    out = v.match("kay://entity/artifact/contract", with_search=True)
    assert len(out) == 2
    assert out[0].reason.startswith("graph:")
    assert out[1].reason.startswith("search:")
    assert out[0].score > out[1].score


# --- caps, idempotence, and the no-write invariant ---------------------------


def test_proposals_are_capped_per_document(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    statements = "\n".join(f"  - content: claim number {i}" for i in range(12))
    v.write("Projects/136-a2kay/README.md", f"---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n{statements}\n---\nbody\n")
    v.write(
        "Projects/136-a2kay/artifacts/contract.md",
        "---\ntype: artifact\nid: contract\ntitle: Contract\nparent: '136'\n---\n",
    )
    v.reindex()

    out = v.match("kay://entity/artifact/contract")
    assert len(out) == 5, "one broadly-matching document must not flood the queue"
    assert EvidenceProposalStore(v.graph.connection()).pending_count() == 5


def test_re_matching_does_not_duplicate_or_churn(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _project_with_statement(v)
    v.write(
        "Projects/136-a2kay/artifacts/contract.md",
        "---\ntype: artifact\nid: contract\ntitle: Contract\nparent: '136'\n---\n",
    )
    v.reindex()

    assert len(v.match("kay://entity/artifact/contract")) == 1
    assert v.match("kay://entity/artifact/contract") == [], "already proposed, so nothing new"
    assert EvidenceProposalStore(v.graph.connection()).pending_count() == 1


def test_a_dismissed_pair_is_not_re_proposed(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    _project_with_statement(v)
    v.write(
        "Projects/136-a2kay/artifacts/contract.md",
        "---\ntype: artifact\nid: contract\ntitle: Contract\nparent: '136'\n---\n",
    )
    v.reindex()
    out = v.match("kay://entity/artifact/contract")
    admin = AdminRouter(layout=v.layout, ontology=v.ontology, graph=v.graph)
    asyncio.run(admin.dismiss_evidence_proposal(statement_uri=out[0].statement_uri, evidence_uri="kay://entity/artifact/contract"))

    assert v.match("kay://entity/artifact/contract") == []
    assert EvidenceProposalStore(v.graph.connection()).pending_count() == 0


def test_matching_writes_nothing_to_the_vault(tmp_path: Path) -> None:
    """D3: a proposal never attaches evidence, at any score."""
    v = _vault(tmp_path)
    _project_with_statement(v)
    subject = v.write(
        "Projects/136-a2kay/artifacts/contract.md",
        "---\ntype: artifact\nid: contract\ntitle: Contract\nparent: '136'\n---\n",
    )
    v.reindex()
    project_md = v.layout.vault_root / "Projects" / "136-a2kay" / "README.md"
    before = project_md.read_bytes()
    stmt_before = EvidenceProposalStore(v.graph.connection()).open_statements()[0]

    assert len(v.match("kay://entity/artifact/contract")) == 1

    assert project_md.read_bytes() == before, "the subject's statements frontmatter must be untouched"
    assert subject.exists()
    still_open = EvidenceProposalStore(v.graph.connection()).open_statements()
    assert [s.uri for s in still_open] == [stmt_before.uri], "the statement is still open"
