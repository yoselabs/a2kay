from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.core.vault import constitution
from a2kay.core.vault.layout import VaultLayout
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.graph.store import GraphStore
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
    store = OntologyStore.for_layout(layout)
    store.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=store, ref_resolver=graph)
    return OntologyRouter(store=store, validation=validation, constitution_path=layout.constitution_path), layout


def test_the_rule_ships_in_the_kernel_constitution(tmp_path: Path) -> None:
    parsed = constitution.plugin_rules(["kernel"])
    assert _SCOPE in parsed.sections
    body = parsed.sections[_SCOPE].lower()
    assert "shared" in body
    assert "owned" in body
    assert "projection" in body


def test_the_rule_reaches_both_evidence_kinds(tmp_path: Path) -> None:
    router, _layout = _vault(tmp_path)
    for kind in ("source", "doc"):
        described = asyncio.run(router.describe(type_=kind))
        assert "`source` is shared" in (described.constitution or ""), f"{kind} did not receive the rule"


def test_the_rule_stays_off_kinds_that_are_not_evidence(tmp_path: Path) -> None:
    router, _layout = _vault(tmp_path)
    for kind in ("person", "observation", "conversation"):
        described = asyncio.run(router.describe(type_=kind))
        assert "`source` is shared" not in (described.constitution or ""), kind


def test_the_rule_does_not_settle_captured_versus_produced(tmp_path: Path) -> None:
    body = constitution.plugin_rules(["kernel"]).sections[_SCOPE].lower()
    assert "captured" not in body
    assert "raw_observation" not in body
