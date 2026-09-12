"""Tests for MetaRouter.intro — the discovery handshake (ADR 0015)."""

from __future__ import annotations

import asyncio
import inspect
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.audit_middleware import AuditEmitter
from a2kay.core.layout import VaultLayout
from a2kay.core.write_guard import WriteGuard
from a2kay.routers.entity import EntityRouter
from a2kay.routers.meta import MetaRouter
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from a2kay.verb_derivation import derive_descriptors

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[MetaRouter, EntityRouter, VaultLayout, OntologyStore, GraphStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    emitter = AuditEmitter(store=audit, instance="kay-test")
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_guard=WriteGuard())
    entity.audit = emitter
    meta.audit = emitter
    return meta, entity, layout, ontology, graph


def _run(coro):
    return asyncio.run(coro)


def test_default_intro_returns_all_sections(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = _run(meta.intro())
    assert out.copilot is not None
    assert out.memory is not None
    assert out.skills is not None
    assert out.ontology is not None
    assert out.stats is not None
    # `where_to_look` deliberately left the DEFAULT manifest (lean-l0-ontology D2) —
    # each type's location now rides on its `ontology` line. It is still assembled on
    # request or at L1, which tests/test_lean_l0_ontology.py pins.
    assert out.where_to_look is None


def test_section_filter_narrows_manifest(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology", "stats"]))
    assert out.ontology is not None
    assert out.stats is not None
    assert out.copilot is None
    assert out.memory is None
    assert out.skills is None


def test_ontology_section_lists_each_kind_once(tmp_path: Path) -> None:
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology"]))
    assert out.ontology is not None
    names = [k.name for k in out.ontology]
    assert sorted(names) == sorted(ontology.names())


def test_intro_pairs_each_kind_with_its_when_to_use(tmp_path: Path) -> None:
    """discovery-handshake (lean-ontology): intro surfaces each shipped kind paired
    with its `when_to_use` trigger, and carries no per-kind field schema."""
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology"]))
    assert out.ontology is not None
    # k pack = kernel's 15 kinds (10 original + register/register_item/journal/stage
    # + inbox_file) + k's 3 additions (scoping_doc, profile, company) = 18.
    assert len(out.ontology) == 18
    for kind in out.ontology:
        assert kind.when_to_use, f"{kind.name} missing when_to_use trigger"
        assert kind.when_to_use == ontology.get(kind.name).when_to_use
        # No per-kind field schema on the intro menu.
        assert not hasattr(kind, "fields")


def test_ontology_section_surfaces_shape(tmp_path: Path) -> None:
    """Shape is write-time structure, so it is L1-only (lean-l0-ontology D1)."""
    meta, *_ = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology"], detail=True))
    assert out.ontology is not None
    by_name = {k.name: k for k in out.ontology}
    assert by_name["project"].structure.shape == "container"
    assert by_name["decision"].structure.shape == "leaf"


def test_stats_sum_to_node_total_and_broken_refs(tmp_path: Path) -> None:
    meta, entity, _l, _o, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}))
    out = _run(meta.intro(sections=["stats"]))
    assert out.stats is not None
    assert out.stats.nodes_total == len(graph.all_nodes())
    assert sum(kc.count for kc in out.stats.per_type) == out.stats.nodes_total
    assert out.stats.broken_refs == len(graph.broken_refs())


def test_l0_caps_memory_and_signals_more(tmp_path: Path) -> None:
    meta, entity, *_ = _setup(tmp_path)
    for i in range(4):
        _run(entity.create(type_="project", id_=str(i + 1), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    out = _run(meta.intro(sections=["memory"], max_entities_per_section=2))
    assert out.memory is not None
    assert out.memory.recent_shown == 2
    assert out.memory.recent_total > out.memory.recent_shown


def test_detail_expands_prose(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.prompt_path.write_text("# prompt\n\n" + ("word " * 400), encoding="utf-8")
    l0 = _run(meta.intro(sections=["copilot"], detail=False))
    l1 = _run(meta.intro(sections=["copilot"], detail=True))
    assert l0.copilot is not None and l1.copilot is not None
    assert len(l1.copilot.text or "") > len(l0.copilot.text or "")


def test_missing_profile_does_not_error(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = _run(meta.intro(sections=["user"]))
    assert out.user is not None
    assert out.user.text is None


def test_empty_vault_still_introduces_itself(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = _run(meta.intro())
    assert out.ontology  # bootstrap kinds present
    assert out.stats is not None
    assert out.copilot is not None and out.copilot.text is not None


def test_intro_constitution_carries_global_and_scope_spine(tmp_path: Path) -> None:
    """intro's constitution section = global body + the non-global scope headings, NOT the
    full scoped bodies (those are the write-time slice on ontology.describe)."""
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.write_text(
        "## global\n\nEvery entity earns its structure.\n\n## statements\n\n- Confidence never becomes basis.\n",
        encoding="utf-8",
    )
    out = _run(meta.intro(sections=["constitution"]))
    assert out.constitution is not None
    assert "Every entity earns its structure." in (out.constitution.global_rules or "")
    assert "statements" in out.constitution.scopes
    # The scoped body is NOT inlined at connect-time.
    assert "Confidence never becomes basis" not in (out.constitution.global_rules or "")


def test_intro_constitution_absent_is_null(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    # No constitution seed in this vault (k pack ships none yet at test time).
    layout = _setup(tmp_path)[2]
    layout.constitution_path.unlink(missing_ok=True)
    out = _run(meta.intro(sections=["constitution"]))
    assert out.constitution is None


def test_default_intro_includes_constitution_section(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.write_text("## global\n\nrule\n", encoding="utf-8")
    out = _run(meta.intro())
    assert out.constitution is not None


def test_l0_serialized_size_is_bounded(tmp_path: Path) -> None:
    """L0 default manifest stays compact (≈400-token target → char ceiling)."""
    meta, entity, *_ = _setup(tmp_path)
    for i in range(20):
        _run(entity.create(type_="project", id_=str(i + 1), slug=f"p{i}", frontmatter={"title": f"Project number {i}"}))
    out = _run(meta.intro())
    size = len(out.model_dump_json())
    # Ceiling already sat at 4517 on main before signal/purchase_list (pre-existing
    # ontology growth from decision/source), which added ~78 chars — bumped past that
    # combined size, not blown open by this change alone. register-journal-stage-kinds
    # adds 4 more first-class kernel kinds (register, register_item, journal, stage) to
    # the always-on ontology menu, growing L0 to ~6.3K chars — bumped again accordingly.
    # Revisit if it keeps climbing (a lean-ontology L0/L1 split is the eventual fix).
    # attachment-ingestion adds a 15th kernel kind (`inbox_file`) to the always-on menu
    # plus an `inbox` section (~40 chars when empty) — ~200 total. Its `when_to_use` was
    # deliberately kept to one line; the rationale lives in ADR 0034, not the type menu.
    # This is the third bump, and the L0/L1 split is now overdue rather than eventual.
    assert size < 6800, f"L0 manifest too large: {size} chars"


def test_l0_stays_bounded_with_pending_evidence_proposals(tmp_path: Path) -> None:
    """The `verification` section must fit inside the ceiling, not raise it a fourth time."""
    meta, entity, layout, ontology, graph = _setup(tmp_path)
    for i in range(20):
        _run(entity.create(type_="project", id_=str(i + 1), slug=f"p{i}", frontmatter={"title": f"Project number {i}"}))
    (layout.vault_root / "Projects" / "1-p0" / "README.md").write_text(
        "---\ntype: project\nid: '1'\ntitle: Project number 0\nstatements:\n  - content: A fact awaiting proof\n---\n",
        encoding="utf-8",
    )
    index_vault(layout.vault_root, ontology.schemas, graph)
    for stmt in graph.proposals.open_statements():
        graph.proposals.propose(
            statement_uri=stmt.uri,
            evidence_uri="kay://entity/source/some-document",
            score=1.0,
            reason="graph: parent of the subject",
            created_at="2026-07-22T00:00:00+00:00",
        )

    out = _run(meta.intro())
    assert out.verification is not None
    assert out.verification.total >= 1
    assert len(out.model_dump_json()) < 6800


def test_intro_description_is_self_orienting(tmp_path: Path) -> None:
    doc = inspect.getdoc(MetaRouter.intro) or ""
    assert "first" in doc.lower()
    assert "ontology" in doc.lower()


def test_intro_discoverable_without_server_instructions(tmp_path: Path) -> None:
    """intro is a normally-exposed MCP verb — no server.instructions dependency."""
    c = build_components("kay-test", tmp_path / "vault", tmp_path / "config")
    meta_tools = {d.name: d for d in derive_descriptors(c.meta_router)}
    # Verbs carry their slug-qualified canonical name.
    assert "meta_intro" in meta_tools
    assert "mcp" in meta_tools["meta_intro"].expose  # on the flat catalog, not CLI-only
