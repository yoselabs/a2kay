"""The `source`-vs-`doc` authoring rule reaches the ingests it governs.

Both evidence kinds are easy to confuse at authoring time, and the cost of getting
it wrong is asymmetric: mis-filing a citation as a `doc` over-claims
`documented` strength on something nobody holds.

The rule is seeded in the kernel constitution under the `doc_type, source_type` scope — not
`global` — because constitution sections are delivered by heading-matches-a-field
(`ontology.describe`). `doc_type` and `source_type` are the fields only `doc` and `source`
declare (ADR 0055 moved it off `strength`, which observations and calls share too), so the
rule lands on those two write paths and stays off everyone else's.

What this pins is *delivery*, not prose: that the rule parses, that it reaches
both kinds, and that it does not leak to a kind with no `strength` field.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.core import constitution
from a2kay.core.layout import VaultLayout
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from tests._vault import install_plugin

if TYPE_CHECKING:
    from pathlib import Path

_SCOPE = "doc_type"


def _vault(tmp_path: Path) -> tuple[OntologyRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_plugin(layout, plugin="numbered")
    store = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    store.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=store, ref_resolver=graph)
    return OntologyRouter(store=store, validation=validation, constitution_path=layout.constitution_path), layout


def test_the_rule_ships_in_the_kernel_seed(tmp_path: Path) -> None:
    _router, layout = _vault(tmp_path)
    parsed = constitution.read(layout.constitution_path)
    assert _SCOPE in parsed.sections
    body = parsed.sections[_SCOPE].lower()
    # The settled discriminator: ownership, not possession.
    assert "shared" in body
    assert "owned" in body
    assert "projection" in body


def test_the_rule_reaches_both_evidence_kinds(tmp_path: Path) -> None:
    router, _layout = _vault(tmp_path)
    for kind in ("source", "doc"):
        described = asyncio.run(router.describe(type_=kind))
        assert "`source` is shared" in (described.constitution or ""), f"{kind} did not receive the rule"


def test_the_rule_stays_off_kinds_that_are_not_evidence(tmp_path: Path) -> None:
    """Delivery is heading-matches-a-field; `person` and `observation` declare neither field."""
    router, _layout = _vault(tmp_path)
    for kind in ("person", "observation", "call"):
        described = asyncio.run(router.describe(type_=kind))
        assert "`source` is shared" not in (described.constitution or ""), kind


def test_the_rule_does_not_settle_captured_versus_produced(tmp_path: Path) -> None:
    """An open question must not be answered by a seed nobody debated.

    Bead a2kay-dz0c.6 parks the captured-proof (an ID scan, a call recording) vs
    produced-deliverable (a deck you authored) line until it actually bites; both
    land on `doc` today. The constitution stays silent on it rather than
    settling it by implication.

    Silence is the assertion here, so this test is the thing that notices if someone
    later slips the distinction in as prose — at which point they should go settle
    the ontology question instead. (An HTML-comment caveat was tried and removed:
    `constitution.parse` keeps comments in the delivered body, so it would have
    reached every `source`/`doc` write as noise.)
    """
    _router, layout = _vault(tmp_path)
    body = constitution.read(layout.constitution_path).sections[_SCOPE].lower()
    assert "captured" not in body
    assert "raw_observation" not in body
