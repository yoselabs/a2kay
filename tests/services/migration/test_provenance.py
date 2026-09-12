"""Provenance index: source_path -> entity uri, one pass over vault frontmatter."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.migration.provenance import build_index

if TYPE_CHECKING:
    from pathlib import Path


def _write(vault: Path, rel: str, fm_lines: str, body: str = "x") -> None:
    p = vault / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\n{fm_lines}\n---\n{body}\n", encoding="utf-8")


def test_index_maps_source_path_to_uri(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nsource_path: Inbox/one.md")
    _write(vault, "Notes/b.md", "type: note\nid: b\nsource_path: Inbox/two.md")
    index = build_index(vault)
    assert index == {
        "Inbox/one.md": "kay://entity/note/a",
        "Inbox/two.md": "kay://entity/note/b",
    }


def test_entities_without_source_path_are_absent(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nsource_path: Inbox/one.md")
    _write(vault, "Notes/plain.md", "type: note\nid: plain")  # no provenance
    index = build_index(vault)
    assert index == {"Inbox/one.md": "kay://entity/note/a"}


def test_index_skips_config_and_overlays(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _write(vault, "Notes/a.md", "type: note\nid: a\nsource_path: Inbox/one.md")
    _write(vault, ".a2kay/templates/note.md", "type: note\nid: tpl\nsource_path: bogus.md")
    _write(vault, "Notes/a.distilled.md", "type: note\nid: over\nsource_path: bogus2.md")
    index = build_index(vault)
    assert index == {"Inbox/one.md": "kay://entity/note/a"}
