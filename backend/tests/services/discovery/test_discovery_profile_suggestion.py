"""discovery.profile_suggestion — the non-mutating kernel-edit proposal packet (ADR 0037).

Deterministic assembly: the full kernel body + identity signals (backlinks,
recency, type counts, staleness) + guidance pointing at update. Reads only;
mutates nothing. Degrades cleanly when no kernel exists.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.services.discovery import sections as discovery
from tests._helpers import run

if TYPE_CHECKING:
    from tests.conftest import Vault


def test_packet_returns_full_kernel_and_signals(vault: Vault) -> None:
    layout, ontology, graph, entity = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    long_body = "I am Robin. " + ("Lots of identity prose. " * 80)  # > intro truncation
    run(entity.create(type_="profile", id_="me", title="Robin", body=long_body))
    # A project that links to the profile projects identity onto it.
    run(entity.create(type_="project", id_="1", title="P", body="Owner [[me]]."))

    out = discovery.profile_suggestion(layout, graph, ontology.schemas, visibility=FULL)

    assert out.has_kernel is True
    assert out.current_kernel is not None
    assert out.current_kernel.strip() == long_body.strip()  # FULL, not truncated
    assert len(out.current_kernel) > 600
    assert out.recent  # recently-touched entities present
    assert any(kc.type == "project" for kc in out.type_counts)
    assert 'update(ref="profile/me"' in out.guidance


def test_backlinks_are_surfaced_as_identity_projection(vault: Vault) -> None:
    layout, ontology, graph, entity = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    run(entity.create(type_="profile", id_="me", title="Robin", body="me"))
    run(entity.create(type_="project", id_="9", title="Proj", body="See [[me]]."))

    out = discovery.profile_suggestion(layout, graph, ontology.schemas, visibility=FULL)

    assert out.backlinks_total >= 1
    assert any(b.type == "project" and b.id == "9" for b in out.identity_backlinks)


def test_assembler_mutates_nothing(vault: Vault) -> None:
    layout, ontology, graph, entity = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    run(entity.create(type_="profile", id_="me", title="Robin", body="me"))
    kernel = layout.vault_root / "Profile" / "me.md"
    before = kernel.read_text(encoding="utf-8")
    nodes_before = len(graph.all_nodes(visibility=FULL))

    discovery.profile_suggestion(layout, graph, ontology.schemas, visibility=FULL)

    assert kernel.read_text(encoding="utf-8") == before
    assert len(graph.all_nodes(visibility=FULL)) == nodes_before


def test_no_kernel_degrades_cleanly(vault: Vault) -> None:
    layout, ontology, graph, _e = vault.layout, vault.ontology, vault.graph, vault.entity_router()

    out = discovery.profile_suggestion(layout, graph, ontology.schemas, visibility=FULL)

    assert out.has_kernel is False
    assert out.current_kernel is None
    assert 'create(type="profile", id="me"' in out.guidance
    assert out.staleness.kernel_is_stale is False
