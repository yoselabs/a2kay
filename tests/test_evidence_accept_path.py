"""Accepting a proposal is an ordinary write (evidence-verification D5).

The one test that pins the whole feature's shape. There is no accept verb, no
basis-mutation path, and no "apply proposal" code — a human appends the evidence
ref to the statement with `entity.update`, and everything else follows from the
derivations that already shipped:

    entity.update  →  reindex  →  supported_by resolves  →  basis lifts off
                                  `asserted`  →  the statement stops being open
                                  →  the proposal leaves the pending queue

Which means the queue drains itself. If this test ever needs an accept verb to
pass, the design has regressed into a second source of truth for `basis`.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path

_NOW = "2026-07-22T00:00:00+00:00"
_STATEMENT = "Robin's employer is Acme"


def test_appending_the_evidence_ref_drains_the_proposal(tmp_path: Path) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")

    def write(rel: str, text: str) -> None:
        p = layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def reindex() -> None:
        index_vault(layout.vault_root, ontology.schemas, graph)

    # A project asserting one unproven statement, and a documented source that
    # arrived later and could prove it. `Sources/{id}-{slug}.md` is the k pack's
    # pattern (kernel's is unprefixed) — the file must match or it never indexes.
    write(
        "Projects/136-a2kay/README.md",
        f"---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n  - content: {_STATEMENT}\n    link: \"[[Robin Vale]]\"\n---\nbody\n",
    )
    write("People/robin-vale.md", "---\ntype: person\nid: robin-vale\ntitle: Robin Vale\n---\n")
    write("Sources/acme-contract.md", "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nscan\n")
    reindex()

    (stmt,) = graph.proposals.open_statements()
    graph.proposals.propose(
        statement_uri=stmt.uri,
        evidence_uri="kay://entity/source/acme",
        score=100.0,
        reason="graph: linked from the subject",
        created_at=_NOW,
    )
    assert graph.proposals.pending_count() == 1

    # The accept: an ordinary entity.update appending the evidence ref. No verb
    # named for proposals is involved, and nothing writes `basis`.
    read = asyncio.run(entity.read(type_="project", id_="136"))
    statements = [dict(s) for s in read.frontmatter["statements"]]
    statements[0]["evidence"] = ["[[acme]]"]
    asyncio.run(
        entity.update(type_="project", id_="136", frontmatter={**read.frontmatter, "statements": statements}, if_version=read.version),
    )
    reindex()

    # The statement kept its identity (its `content` is unchanged, and the uri
    # hashes content) but is no longer open, so the queue drained itself.
    assert graph.proposals.open_statements() == []
    assert graph.proposals.pending_count() == 0
    assert graph.proposals.pending() == []

    props = dict(graph.props_for(stmt.uri))
    assert props["basis"] == "documented"

    # And the proposal row survives — it was accepted, not dismissed, and the
    # matcher must still refuse to re-offer the pair if the statement reopens.
    assert graph.proposals.proposed_evidence_for("kay://entity/source/acme") == {stmt.uri}
