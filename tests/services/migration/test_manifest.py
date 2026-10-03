"""Migration manifest: per-file entries, round-trip, validation, hash-delta."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.migration.manifest import (
    Entry,
    Manifest,
    ManifestHeader,
    classify_sources,
    source_hash,
    validate,
)

if TYPE_CHECKING:
    from pathlib import Path

_KINDS = {"note", "research", "project"}


def _entry(source_path: str = "Researches/139-x/readme.md", **over) -> Entry:
    base = {
        "source_path": source_path,
        "source_hash": source_hash(b"body"),
        "target_kind": "research",
        "id": "139",
        "frontmatter": {"title": "X", "status": "open"},
        "clean_body": "line one\nline two\n",
        "relations": [{"name": "decision", "target": "Researches/139-x/decisions/0001-y.md"}],
        "action": "create",
    }
    base.update(over)
    return Entry(**base)


def test_entry_round_trips(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    e = _entry()
    m.write_entry(e)
    got = m.read_entries()
    assert len(got) == 1
    r = got[0]
    assert r.source_path == e.source_path
    assert r.source_hash == e.source_hash
    assert r.target_kind == "research"
    assert r.id == "139"
    assert r.frontmatter == {"title": "X", "status": "open"}
    assert r.clean_body == "line one\nline two\n"
    assert r.relations == [{"name": "decision", "target": "Researches/139-x/decisions/0001-y.md"}]
    assert r.action == "create"


def test_a_long_path_with_double_spaces_round_trips(tmp_path: Path) -> None:
    # A wrapped plain scalar folds its line break into one space: "Deck  January" came
    # back "Deck January", naming a file that does not exist.
    rel = "Researches/028-estimation/projects/eldo/AirCare  Pitch Deck  January  2026-1.pdf"
    m = Manifest(tmp_path / "man")
    m.write_entry(_entry(rel, attachment=rel))
    got = m.read_entries()[0]
    assert (got.source_path, got.attachment) == (rel, rel)


def test_per_file_layout(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    m.write_header(ManifestHeader(source_root="/vault", ontology_pack="k"))
    for i in range(3):
        m.write_entry(_entry(source_path=f"Notes/{i}.md", target_kind="note", id=None))
    assert (m.dir / "manifest.yml").exists()
    entry_files = sorted((m.dir / "entries").glob("*.yml"))
    assert len(entry_files) == 3
    # Editing one entry file leaves the others untouched.
    first = entry_files[0]
    original_others = {p: p.read_text() for p in entry_files[1:]}
    first.write_text(first.read_text() + "\n# touched\n")
    for p, txt in original_others.items():
        assert p.read_text() == txt


def test_validate_rejects_duplicate_source_path(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    m.write_entry(_entry(source_path="Notes/dup.md", target_kind="note"))
    # Force a second entry file with the same source_path.
    (m.dir / "entries" / "dup2.yml").write_text((m.dir / "entries").glob("*.yml").__next__().read_text(), encoding="utf-8")
    errors = validate(m.dir, known_kinds=_KINDS)
    assert any("duplicate" in e.lower() and "Notes/dup.md" in e for e in errors)


def test_validate_rejects_unknown_kind(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    m.write_entry(_entry(target_kind="dashboard"))
    errors = validate(m.dir, known_kinds=_KINDS)
    assert any("dashboard" in e for e in errors)


def test_validate_rejects_missing_field(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    (m.dir / "entries").mkdir(parents=True, exist_ok=True)
    (m.dir / "entries" / "bad.yml").write_text("source_path: X.md\ntarget_kind: note\n", encoding="utf-8")
    errors = validate(m.dir, known_kinds=_KINDS)
    assert errors  # missing source_hash/action/etc.


def test_validate_rejects_malformed_hash(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    m.write_entry(_entry(source_hash="not-a-sha"))
    errors = validate(m.dir, known_kinds=_KINDS)
    assert any("hash" in e.lower() for e in errors)


def test_validate_passes_clean_manifest(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    m.write_entry(_entry(source_path="Notes/a.md", target_kind="note", id=None))
    m.write_entry(_entry(source_path="Notes/b.md", target_kind="note", id=None))
    assert validate(m.dir, known_kinds=_KINDS) == []


def test_classify_sources_by_hash(tmp_path: Path) -> None:
    root = tmp_path / "src"
    (root / "Notes").mkdir(parents=True)
    unchanged = root / "Notes" / "a.md"
    unchanged.write_bytes(b"same")
    changed = root / "Notes" / "b.md"
    changed.write_bytes(b"new-content")
    m = Manifest(tmp_path / "man")
    m.write_entry(_entry(source_path="Notes/a.md", source_hash=source_hash(b"same"), target_kind="note", id=None))
    m.write_entry(_entry(source_path="Notes/b.md", source_hash=source_hash(b"old-content"), target_kind="note", id=None))
    new = root / "Notes" / "c.md"
    new.write_bytes(b"brand new")
    report = classify_sources(m, root, candidates=["Notes/a.md", "Notes/b.md", "Notes/c.md"])
    assert report["Notes/a.md"] == "unchanged"
    assert report["Notes/b.md"] == "changed"
    assert report["Notes/c.md"] == "new"
