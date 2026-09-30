"""Pending evidence proposals are surfaced for triage (evidence-verification D4).

The matcher proposes; a human disposes. Three surfaces make the queue reachable,
and they mirror the inbox-triage trio deliberately (design D4) so there is one
triage idiom in the system rather than two:

* `meta.intro`'s `verification` section — the prompt at connect time.
* `graph.validate_vault`'s `pending_evidence` findings — the check, so the queue
  is verifiable and not merely surfaced.
* the CLI-only `admin` verbs — list and dismiss, off the agent MCP surface
  (the freeze pins it at thirteen tools).

There is deliberately no *accept* verb: accepting is an ordinary `entity.update`
that appends the evidence ref, which is covered end-to-end in group 5.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from a2kay.core.write_scope import WriteScope
from a2kay.routers._base import VERB_MARKER_ATTR
from a2kay.routers.admin import AdminRouter
from a2kay.routers.graph import GraphRouter
from a2kay.routers.meta import MetaRouter
from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.graph_indexer import index_vault
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore

_NOW = "2026-07-22T00:00:00+00:00"


class _World:
    def __init__(self, layout: VaultLayout, graph: GraphStore, ontology: OntologyStore) -> None:
        self.layout = layout
        self.graph = graph
        self.ontology = ontology
        validation = ValidationService(schemas=ontology, ref_resolver=graph)
        self.meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_scope=WriteScope())
        self.graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
        self.admin = AdminRouter(layout=layout, ontology=ontology, graph=graph)

    def write(self, rel: str, text: str) -> Path:
        p = self.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def reindex(self) -> None:
        index_vault(self.layout.vault_root, self.ontology.schemas, self.graph)

    @property
    def proposals(self) -> Any:
        return EvidenceProposalStore(self.graph.connection())

    def intro_verification(self, *, detail: bool = True, **kw: Any) -> Any:
        return asyncio.run(self.meta.intro(sections=["verification"], detail=detail, **kw)).verification

    def findings(self) -> Any:
        report = asyncio.run(self.graph_router.validate_vault())
        return report, [f for f in report.schema_findings if f.check == "pending_evidence"]


def _world(tmp_path: Path) -> _World:
    v = build_vault(tmp_path)
    layout, ontology = v.layout, v.ontology
    return _World(layout, v.graph, ontology)


def _seed(w: _World, *, statements: int = 1) -> list[str]:
    """A project carrying `statements` open statements; returns their uris."""
    lines = "".join(f'  - content: Fact number {i}\n    link: "[[Robin Vale]]"\n' for i in range(statements))
    w.write(
        "Projects/136-a2kay/README.md",
        f"---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n{lines}---\nbody\n",
    )
    w.write("People/robin-vale.md", "---\ntype: person\nid: robin-vale\ntitle: Robin Vale\n---\n")
    w.write("Sources/doc-signed-offer.md", "---\ntype: source\nid: doc\ntitle: Signed offer\n---\n")
    w.reindex()
    return [s.uri for s in w.proposals.open_statements()]


def _propose(w: _World, stmt_uri: str, *, evidence: str = "kay://entity/source/doc", score: float = 1.0) -> None:
    w.proposals.propose(statement_uri=stmt_uri, evidence_uri=evidence, score=score, reason="graph: parent", created_at=_NOW)


# --- meta.intro --------------------------------------------------------------


def test_intro_reports_zero_when_nothing_is_pending(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _seed(w)
    section = w.intro_verification()
    assert section is not None
    assert section.proposals == []
    assert (section.shown, section.total) == (0, 0)


def test_intro_lists_a_pending_proposal_with_its_statement_and_evidence(tmp_path: Path) -> None:
    w = _world(tmp_path)
    (stmt,) = _seed(w)
    _propose(w, stmt, evidence="kay://entity/source/acme")

    section = w.intro_verification()
    assert (section.shown, section.total) == (1, 1)
    line = section.proposals[0]
    # Both uris ride along: dismissing needs the pair, and no lookup verb exists.
    assert line.statement_uri == stmt
    assert line.evidence_uri == "kay://entity/source/acme"
    assert line.statement == "Fact number 0"
    assert line.subject_uri.endswith("/project/136")
    assert "graph" in line.reason


def test_intro_caps_at_max_entities_and_still_reports_the_total(tmp_path: Path) -> None:
    """A truncated L0 manifest must still say how much is waiting."""
    w = _world(tmp_path)
    stmts = _seed(w, statements=4)
    for s in stmts:
        _propose(w, s)

    section = w.intro_verification(max_entities_per_section=2)
    assert (section.shown, section.total) == (2, 4)


def test_intro_omits_a_dismissed_proposal(tmp_path: Path) -> None:
    w = _world(tmp_path)
    (stmt,) = _seed(w)
    _propose(w, stmt)
    asyncio.run(w.admin.dismiss_evidence_proposal(statement_uri=stmt, evidence_uri="kay://entity/source/doc"))
    assert w.intro_verification().total == 0


def test_verification_section_is_in_the_default_manifest(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _seed(w)
    assert asyncio.run(w.meta.intro()).verification is not None


def test_l0_reports_the_count_and_l1_lists_the_proposals(tmp_path: Path) -> None:
    """Tiered by arithmetic: two uris per line will not fit the L0 ceiling (design D4).

    L0 still carries the whole point of the nag — that something is waiting.
    """
    w = _world(tmp_path)
    (stmt,) = _seed(w)
    _propose(w, stmt)

    l0 = w.intro_verification(detail=False)
    assert (l0.proposals, l0.shown, l0.total) == ([], 0, 1)

    l1 = w.intro_verification(detail=True)
    assert l1.shown == 1
    assert l1.proposals[0].statement_uri == stmt


# --- graph.validate_vault ----------------------------------------------------


def test_validate_vault_emits_one_info_finding_per_pending_proposal(tmp_path: Path) -> None:
    w = _world(tmp_path)
    stmts = _seed(w, statements=2)
    for s in stmts:
        _propose(w, s)

    report, found = w.findings()
    assert len(found) == 2
    assert {f.severity for f in found} == {"info"}
    assert report.summary["pending_evidence"] == 2
    assert "Fact number" in found[0].reason


def test_validate_vault_is_silent_when_the_queue_is_empty(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _seed(w)
    report, found = w.findings()
    assert found == []
    assert "pending_evidence" not in report.summary


# --- the CLI verbs -----------------------------------------------------------


def test_cli_lists_pending_proposals_strongest_first(tmp_path: Path) -> None:
    w = _world(tmp_path)
    weak, strong = _seed(w, statements=2)
    _propose(w, weak, score=1.0)
    _propose(w, strong, score=99.0)

    rows = asyncio.run(w.admin.list_evidence_proposals())
    assert [r["statement_uri"] for r in rows] == [strong, weak]
    assert rows[0]["score"] == 99.0


def test_cli_dismisses_a_proposal_by_its_pair(tmp_path: Path) -> None:
    w = _world(tmp_path)
    (stmt,) = _seed(w)
    _propose(w, stmt)

    out = asyncio.run(w.admin.dismiss_evidence_proposal(statement_uri=stmt, evidence_uri="kay://entity/source/doc"))
    assert out.dismissed is True
    assert asyncio.run(w.admin.list_evidence_proposals()) == []
    # And it stays dismissed: re-proposing the same pair is refused.
    assert w.proposals.propose(statement_uri=stmt, evidence_uri="kay://entity/source/doc", score=9.0, reason="x", created_at=_NOW) is False


def test_cli_dismissing_twice_reports_no_change(tmp_path: Path) -> None:
    w = _world(tmp_path)
    (stmt,) = _seed(w)
    _propose(w, stmt)
    asyncio.run(w.admin.dismiss_evidence_proposal(statement_uri=stmt, evidence_uri="kay://entity/source/doc"))
    out = asyncio.run(w.admin.dismiss_evidence_proposal(statement_uri=stmt, evidence_uri="kay://entity/source/doc"))
    assert out.dismissed is False


def test_the_triage_verbs_stay_off_the_agent_mcp_surface(tmp_path: Path) -> None:
    """The MCP surface is frozen at thirteen tools; these are operator kit."""
    for name in ("list_evidence_proposals", "dismiss_evidence_proposal"):
        marker = getattr(getattr(AdminRouter, name), VERB_MARKER_ATTR)
        assert marker.expose == ("cli",)  # cli only — no `mcp`, no `api`
