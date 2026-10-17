"""Tests for discovery section assemblers (ADR 0015 / a2kay-discovery)."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.services import discovery
from tests._helpers import run

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from tests.conftest import Vault


# --- copilot ----------------------------------------------------------------


def test_copilot_reads_prompt_stub(vault: Vault) -> None:
    layout, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    section = discovery.copilot_section(layout)
    assert section.text is not None
    assert "intro" in section.text


def test_copilot_none_when_prompt_absent(vault: Vault) -> None:
    layout, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    layout.prompt_path.unlink()
    assert discovery.copilot_section(layout).text is None


def test_copilot_truncates_at_l0(vault: Vault) -> None:
    layout, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    layout.prompt_path.write_text("# prompt\n\n" + ("word " * 400), encoding="utf-8")
    l0 = discovery.copilot_section(layout, detail=False).text or ""
    l1 = discovery.copilot_section(layout, detail=True).text or ""
    assert "call with detail=True" in l0
    assert len(l1) > len(l0)


def test_l0_drops_whole_rules_and_never_cuts_one_mid_sentence(vault: Vault) -> None:
    """a2kay-6x01.4: the vault's second rule reached agents as "resolves only while glo…"."""
    rules = [f"- Rule {n}: " + "a link label names its target and never its kind or status, " * 3 + "ever." for n in range(1, 6)]
    vault.layout.constitution_path.write_text("## global\n\n" + "\n".join(rules) + "\n", encoding="utf-8")

    section, whole = discovery.constitution_section(vault.layout), discovery.constitution_section(vault.layout, detail=True)
    assert section is not None and whole is not None
    l0 = section.global_rules or ""
    shown = [line for line in l0.splitlines() if line.startswith("- ")]
    assert shown, "at least one whole rule fits"
    assert all(line in rules for line in shown), "every rule shown is whole"
    assert f"{5 - len(shown)} more paragraph(s) or rule(s) — call with detail=True" in l0
    assert (whole.global_rules or "").count("- Rule") == 5


# --- user -------------------------------------------------------------------


def _write_profile(layout: VaultLayout, name: str, body: str) -> None:
    p = layout.vault_root / "Profile" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\ntype: profile\n---\n{body}\n", encoding="utf-8")


def test_user_missing_when_no_profile(vault: Vault) -> None:
    layout, ontology, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    section = discovery.user_section(layout, ontology.schemas, visibility=FULL)
    assert section.status == "missing"
    assert section.text is None
    assert "source" not in type(section).model_fields  # the section names no file


def test_user_falls_back_to_kernel(vault: Vault) -> None:
    layout, ontology, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    _write_profile(layout, "me.md", "I am Robin, an architect.")
    section = discovery.user_section(layout, ontology.schemas, visibility=FULL)
    assert section.status == "ok"
    assert section.ref == "profile/me"
    assert "Robin" in (section.text or "")


def test_user_prefers_real_distilled_overlay(vault: Vault) -> None:
    layout, ontology, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    _write_profile(layout, "me.md", "kernel body")
    _write_profile(layout, "me.distilled.md", "Distilled: Robin, architect, builds a2kit and Kay.")
    section = discovery.user_section(layout, ontology.schemas, visibility=FULL)
    assert "Distilled" in (section.text or "")
    assert "kernel body" not in (section.text or "")


def test_user_stub_distilled_falls_back_to_kernel(vault: Vault) -> None:
    layout, ontology, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    _write_profile(layout, "me.md", "kernel body")
    # a near-empty / comment-only distilled file is a stub
    (layout.vault_root / "Profile" / "me.distilled.md").write_text("---\ntype: profile\n---\n<!-- regen pending -->\n", encoding="utf-8")
    section = discovery.user_section(layout, ontology.schemas, visibility=FULL)
    assert section.text == "kernel body"


# --- map --------------------------------------------------------------------


def test_map_recency_ignores_file_mtime(vault: Vault) -> None:
    """A checkout resets every mtime; `recent` reads the graph's domain time (`when`)."""
    layout, ontology, graph, entity = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    run(entity.create(type_="capture", id_="1", title="Older", fields={"arrived_at": "2026-01-01T09:00:00Z"}))
    run(entity.create(type_="capture", id_="2", title="Newer", fields={"arrived_at": "2026-02-01T09:00:00Z"}))
    older = next(n for n in graph.all_nodes(visibility=FULL) if n.id == "1" and n.path)
    assert older.path is not None
    os.utime(layout.vault_root / older.path, (9_999_999_999, 9_999_999_999))  # newest file on disk
    section = discovery.map_section(ontology, graph, visibility=FULL)
    assert [r.ref for r in section.kinds[0].recent] == ["capture/2", "capture/1"]


# --- skills -----------------------------------------------------------------


def test_skills_empty_when_dir_bare(vault: Vault) -> None:
    layout, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    assert discovery.skills_section(layout).skills == []


def test_skills_indexes_skill_dirs(vault: Vault) -> None:
    layout, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    skill = layout.skills_dir / "triage"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text("---\nname: triage\ndescription: Sort the inbox.\n---\nbody\n", encoding="utf-8")
    section = discovery.skills_section(layout)
    assert len(section.skills) == 1
    assert section.skills[0].name == "triage"
    assert section.skills[0].description == "Sort the inbox."


# --- ontology / stats -----------------------------------------------


def test_ontology_lists_each_type_once(vault: Vault) -> None:
    _l, ontology, *_ = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    lines = discovery.ontology_section(ontology)
    names = [line.name for line in lines]
    assert len(names) == len(set(names)) == len(ontology.names())
    # Each intro type line carries its when_to_use trigger (lean-ontology D-4).
    assert all(line.when_to_use for line in lines)


def test_stats_carry_node_total_broken_refs_and_no_per_kind_list(vault: Vault) -> None:
    layout, _o, graph, entity = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    run(entity.create(type_="project", id_="1", title="P", body="Notes.\n"))
    section = discovery.stats_section(layout, graph, visibility=FULL)
    assert section.nodes_total == len(graph.all_nodes(visibility=FULL)) == 1
    assert section.broken_refs == len(graph.broken_refs_seen(visibility=FULL))
    assert set(section.model_dump()) == {"nodes_total", "broken_refs", "unindexed_files"}


def test_stats_empty_vault_reports_zero(vault: Vault) -> None:
    layout, _o, graph, _e = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    section = discovery.stats_section(layout, graph, visibility=FULL)
    assert section.nodes_total == 0
    assert section.unindexed_files == 0


def test_unindexed_files_count_markdown_that_is_no_entity(vault: Vault) -> None:
    """discovery-handshake: two entities and three markdown files that match no kind -> 3."""
    layout, _o, graph, entity = vault.layout, vault.ontology, vault.graph, vault.entity_router()
    run(entity.create(type_="project", id_="1", title="Fabrikam move", body="Notes.\n"))
    run(entity.create(type_="company", id_="2", title="Fabrikam"))
    loose = layout.vault_root / "Loose"
    loose.mkdir()
    for name in ("one", "two", "three"):
        (loose / f"{name}.md").write_text(f"# {name}\n\nA stray note.\n", encoding="utf-8")
    assert discovery.stats_section(layout, graph, visibility=FULL).unindexed_files == 3


# --- stub helper ------------------------------------------------------------
