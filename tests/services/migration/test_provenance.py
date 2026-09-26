"""Provenance index: k_source -> the entities migrated from it, one pass over frontmatter.

A LIST per source: six K sources fanned out under an earlier hand pass, and a plain
`dict[str, str]` silently kept whichever entity it saw last (a2kay-37t).

The vault's provenance field is `k_source` (migration-runbook D10), and 229 of
a2kay-vault's entities carry it. This module used to read `source_path`, which
NO vault entity has ever carried, so the index came back empty and the writer's
upsert could not recognise a single already-migrated entity — a second pass
would have created 229 duplicates. `source_path` is still accepted on read,
because a reader over source accepts every spelling (AGENTS.md section 2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType
from a2kay.services.migration.provenance import build_index

if TYPE_CHECKING:
    from pathlib import Path


_SCHEMAS = {"note": EntityType(name="note", file_pattern="Notes/{slug}.md")}


def _write(vault: Path, rel: str, fm_lines: str, body: str = "x") -> None:
    p = vault / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\n{fm_lines}\n---\n{body}\n", encoding="utf-8")


def test_index_maps_source_path_to_uri(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nsource_path: Inbox/one.md")
    _write(vault, "Notes/b.md", "type: note\nid: b\nsource_path: Inbox/two.md")
    index = build_index(vault, _SCHEMAS)
    assert index == {
        "Inbox/one.md": ["kay://entity/note/a"],
        "Inbox/two.md": ["kay://entity/note/b"],
    }


def test_entities_without_source_path_are_absent(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nsource_path: Inbox/one.md")
    _write(vault, "Notes/plain.md", "type: note\nid: plain")  # no provenance
    index = build_index(vault, _SCHEMAS)
    assert index == {"Inbox/one.md": ["kay://entity/note/a"]}


def test_index_skips_config_and_overlays(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nsource_path: Inbox/one.md")
    _write(vault, ".a2kay/templates/note.md", "type: note\nid: tpl\nsource_path: bogus.md")
    _write(vault, "Notes/a.distilled.md", "type: note\nid: over\nsource_path: bogus2.md")
    index = build_index(vault, _SCHEMAS)
    assert index == {"Inbox/one.md": ["kay://entity/note/a"]}


def test_index_maps_k_source_to_uri(tmp_path: Path) -> None:
    # The field the vault and the runbook actually use.
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nk_source: Projects/146-Pied Piper Hotels-payments")
    assert build_index(vault, _SCHEMAS) == {"Projects/146-Pied Piper Hotels-payments": ["kay://entity/note/a"]}


def test_k_source_wins_when_an_entity_somehow_carries_both(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nk_source: Real/one.md\nsource_path: Legacy/one.md")
    index = build_index(vault, _SCHEMAS)
    assert index["Real/one.md"] == ["kay://entity/note/a"]
    assert "Legacy/one.md" not in index


def test_a_real_shaped_vault_resolves_every_migrated_entity(tmp_path: Path) -> None:
    # The regression that matters: before this, a vault of k_source-stamped
    # entities indexed to {} and every one of them looked new to the writer.
    vault = tmp_path / "v"
    for n in range(5):
        _write(vault, f"Notes/n{n}.md", f"type: note\nid: n{n}\nk_source: Projects/{n}-x\nmigration_status: full")
    assert len(build_index(vault, _SCHEMAS)) == 5


def test_a_numbered_entity_is_indexed_by_its_folder_not_its_frontmatter(tmp_path: Path) -> None:
    """ADR 0036: a numbered kind writes no `id:`, so provenance must not read one.
    Where an old file still carries a disagreeing id, the folder is the identity."""
    vault = tmp_path / "v"
    schemas = {"project": EntityType(name="project", file_pattern="Projects/{id:03}-{slug}/README.md")}
    _write(vault, "Projects/085-acme/README.md", "type: project\nk_source: Projects/085-acme")
    _write(vault, "Projects/075-fabrikam/README.md", "type: project\nid: 61\nk_source: Projects/075-fabrikam")
    assert build_index(vault, schemas) == {
        "Projects/085-acme": ["kay://entity/project/85"],
        "Projects/075-fabrikam": ["kay://entity/project/75"],
    }
