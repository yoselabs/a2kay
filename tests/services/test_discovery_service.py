"""Tests for discovery section assemblers (ADR 0015 / a2kay-discovery)."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.services import discovery
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore


def _setup(tmp_path: Path) -> tuple[VaultLayout, OntologyStore, GraphStore, EntityRouter]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return layout, ontology, graph, entity


# --- copilot ----------------------------------------------------------------


def test_copilot_reads_prompt_stub(tmp_path: Path) -> None:
    layout, *_ = _setup(tmp_path)
    section = discovery.copilot_section(layout)
    assert section.text is not None
    assert "intro" in section.text


def test_copilot_none_when_prompt_absent(tmp_path: Path) -> None:
    layout, *_ = _setup(tmp_path)
    layout.prompt_path.unlink()
    assert discovery.copilot_section(layout).text is None


def test_copilot_truncates_at_l0(tmp_path: Path) -> None:
    layout, *_ = _setup(tmp_path)
    layout.prompt_path.write_text("# prompt\n\n" + ("word " * 400), encoding="utf-8")
    l0 = discovery.copilot_section(layout, detail=False).text or ""
    l1 = discovery.copilot_section(layout, detail=True).text or ""
    assert "truncated" in l0
    assert len(l1) > len(l0)


# --- user -------------------------------------------------------------------


def _write_profile(layout: VaultLayout, name: str, body: str) -> None:
    p = layout.vault_root / "Profile" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\ntype: profile\n---\n{body}\n", encoding="utf-8")


def test_user_none_when_no_profile(tmp_path: Path) -> None:
    layout, ontology, *_ = _setup(tmp_path)
    section = discovery.user_section(layout, ontology.schemas)
    assert section.text is None
    assert section.source is None


def test_user_falls_back_to_kernel(tmp_path: Path) -> None:
    layout, ontology, *_ = _setup(tmp_path)
    _write_profile(layout, "me.md", "I am Robin, an architect.")
    section = discovery.user_section(layout, ontology.schemas)
    assert section.source == "me.md"
    assert "Robin" in (section.text or "")


def test_user_prefers_real_distilled_overlay(tmp_path: Path) -> None:
    layout, ontology, *_ = _setup(tmp_path)
    _write_profile(layout, "me.md", "kernel body")
    _write_profile(layout, "me.distilled.md", "Distilled: Robin, architect, builds a2kit and Kay.")
    section = discovery.user_section(layout, ontology.schemas)
    assert section.source == "me.distilled.md"
    assert "Distilled" in (section.text or "")


def test_user_stub_distilled_falls_back_to_kernel(tmp_path: Path) -> None:
    layout, ontology, *_ = _setup(tmp_path)
    _write_profile(layout, "me.md", "kernel body")
    # a near-empty / comment-only distilled file is a stub
    (layout.vault_root / "Profile" / "me.distilled.md").write_text("---\ntype: profile\n---\n<!-- regen pending -->\n", encoding="utf-8")
    section = discovery.user_section(layout, ontology.schemas)
    assert section.source == "me.md"


# --- memory -----------------------------------------------------------------


def test_memory_recency_ignores_file_mtime(tmp_path: Path) -> None:
    """A checkout resets every mtime; `recent` reads the graph's `updated` stamp (06 §2)."""
    layout, _o, graph, entity = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", slug="older", frontmatter={"title": "Older"}))
    run(entity.create(type_="project", id_="2", slug="newer", frontmatter={"title": "Newer"}))
    graph.set_prop("kay://entity/project/1", "updated", "2026-01-01T00:00:00Z")
    graph.set_prop("kay://entity/project/2", "updated", "2026-02-01T00:00:00Z")
    nodes = graph.all_nodes()
    older = next(n for n in nodes if n.id == "1" and n.path)
    assert older.path is not None
    os.utime(layout.vault_root / older.path, (9_999_999_999, 9_999_999_999))  # newest file on disk
    section = discovery.memory_section(layout, graph, max_entities=5)
    assert section.recent[0].id == "2"
    assert section.recent_total >= 2


def test_memory_caps_to_max_entities(tmp_path: Path) -> None:
    layout, _o, graph, entity = _setup(tmp_path)
    for i in range(4):
        run(entity.create(type_="project", id_=str(i + 1), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    section = discovery.memory_section(layout, graph, max_entities=2)
    assert section.recent_shown == 2
    assert section.recent_total >= 4


def test_memory_reads_context_overlay_when_real(tmp_path: Path) -> None:
    layout, _o, graph, _e = _setup(tmp_path)
    layout.context_distilled_path.write_text("---\n---\nActive focus: shipping a2kay discovery.\n", encoding="utf-8")
    section = discovery.memory_section(layout, graph)
    assert section.context is not None
    assert "Active focus" in section.context


# --- skills -----------------------------------------------------------------


def test_skills_empty_when_dir_bare(tmp_path: Path) -> None:
    layout, *_ = _setup(tmp_path)
    assert discovery.skills_section(layout).skills == []


def test_skills_indexes_skill_dirs(tmp_path: Path) -> None:
    layout, *_ = _setup(tmp_path)
    skill = layout.skills_dir / "triage"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text("---\nname: triage\ndescription: Sort the inbox.\n---\nbody\n", encoding="utf-8")
    section = discovery.skills_section(layout)
    assert len(section.skills) == 1
    assert section.skills[0].name == "triage"
    assert section.skills[0].description == "Sort the inbox."


# --- ontology / where / stats -----------------------------------------------


def test_ontology_lists_each_type_once(tmp_path: Path) -> None:
    _l, ontology, *_ = _setup(tmp_path)
    lines = discovery.ontology_section(ontology)
    names = [line.name for line in lines]
    assert len(names) == len(set(names)) == len(ontology.names())
    # Each intro type line carries its when_to_use trigger (lean-ontology D-4).
    assert all(line.when_to_use for line in lines)


def test_stats_counts_sum_to_node_total(tmp_path: Path) -> None:
    _l, _o, graph, entity = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}))
    section = discovery.stats_section(graph)
    assert section.nodes_total == len(graph.all_nodes())
    assert sum(kc.count for kc in section.per_type) == section.nodes_total
    assert section.broken_refs == len(graph.broken_refs())


def test_stats_per_type_omits_zero_count_kinds(tmp_path: Path) -> None:
    """A registered-but-unused kind is in the `ontology` menu already; a `count: 0`
    row here is bytes without information (lean-stats-nonzero)."""
    _l, ontology, graph, entity = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}))
    run(entity.create(type_="decision", parent="project/1", frontmatter={"title": "D"}))
    section = discovery.stats_section(graph)
    assert {kc.type for kc in section.per_type} == {"project", "decision"}
    assert all(kc.count > 0 for kc in section.per_type)
    # The registered ontology has many more kinds than the two in use.
    assert len(section.per_type) < len(ontology.names())
    # nodes_total still counts every node, and the surviving rows still sum to it.
    assert sum(kc.count for kc in section.per_type) == section.nodes_total


def test_stats_empty_vault_reports_no_rows(tmp_path: Path) -> None:
    _l, _o, graph, _e = _setup(tmp_path)
    section = discovery.stats_section(graph)
    assert section.per_type == []
    assert section.nodes_total == 0


# --- stub helper ------------------------------------------------------------


def test_is_stub_detects_absent_and_placeholder(tmp_path: Path) -> None:
    assert discovery._is_stub(tmp_path, "nope.md") is True
    (tmp_path / "stub.md").write_text("---\n---\n<!-- pending -->\n", encoding="utf-8")
    assert discovery._is_stub(tmp_path, "stub.md") is True
    (tmp_path / "real.md").write_text("---\n---\nThis is a substantive distilled body with real content.\n", encoding="utf-8")
    assert discovery._is_stub(tmp_path, "real.md") is False
