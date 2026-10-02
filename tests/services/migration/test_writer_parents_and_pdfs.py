"""Writer: parent by source path, one PDF per entry (k-delta-migration D6, D7)."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from a2kay.cli.migration_writer import write_manifest
from a2kay.core import frontmatter_io
from a2kay.services.migration.manifest import Entry, Manifest, ManifestHeader, source_hash, validate
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _components(tmp_path: Path):
    return init_and_build("mig", vault_root=tmp_path / "v", config_root=tmp_path / "c", pack="kernel")


def _entry(src: str, kind: str, title: str, **extra: object) -> Entry:
    return Entry(
        source_path=src,
        source_hash=source_hash(title.encode()),
        target_kind=kind,
        frontmatter={"title": title},
        clean_body=f"{title} body",
        **extra,  # type: ignore[arg-type]
    )


def _manifest(tmp_path: Path, entries: list[Entry], source_root: Path | None = None) -> Manifest:
    m = Manifest(tmp_path / "man")
    m.write_header(ManifestHeader(source_root=str(source_root or tmp_path / "src")))
    for e in entries:
        m.write_entry(e)
    return m


def _kinds(c) -> set[str]:
    return set(c.ontology.names())


def test_child_listed_first_is_created_under_its_parent(tmp_path: Path) -> None:
    c = _components(tmp_path)
    research = _entry("Researches/190-gamma/readme.md", "research", "Gamma")
    child = _entry("Researches/190-gamma/axes/one.md", "artifact", "One", parent_source="Researches/190-gamma/readme.md")
    m = _manifest(tmp_path, [research, child])
    assert next(e.source_path for e in m.read_entries()) == child.source_path  # child really comes first
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert len(report.created) == 2
    nested = list(c.layout.vault_root.glob("Researches/*/artifacts/*.md"))
    assert len(nested) == 1
    assert frontmatter_io.read(nested[0]).frontmatter["title"] == "One"


def test_unknown_parent_source_fails_validation(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_entry("Notes/x.md", "artifact", "X", parent_source="Researches/nowhere/readme.md")])
    errors = validate(m.dir, known_kinds=_kinds(c))
    assert any("Notes/x.md" in e and "parent_source" in e for e in errors)


def test_parent_source_may_name_a_linked_entity(tmp_path: Path) -> None:
    c = _components(tmp_path)
    errors = validate(
        _manifest(tmp_path, [_entry("R/new.md", "artifact", "New", parent_source="R")]).dir,
        known_kinds=_kinds(c),
        known_sources={"R"},
    )
    assert errors == []


def test_pdf_is_attached_with_its_hash(tmp_path: Path) -> None:
    c = _components(tmp_path)
    src = tmp_path / "src"
    (src / "R").mkdir(parents=True)
    (src / "R" / "paper.pdf").write_bytes(_PDF)
    m = _manifest(tmp_path, [_entry("R/paper.pdf", "artifact", "Paper", attachment="R/paper.pdf")], source_root=src)
    assert validate(m.dir, known_kinds=_kinds(c)) == []
    run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    (doc_path,) = c.layout.vault_root.glob("Docs/*.md")
    attachments = frontmatter_io.read(doc_path).frontmatter["attachments"]
    assert [(a["name"], a["sha256"]) for a in attachments] == [("paper.pdf", hashlib.sha256(_PDF).hexdigest())]


def test_pdf_is_not_resent_on_update(tmp_path: Path) -> None:
    c = _components(tmp_path)
    src = tmp_path / "src"
    (src / "R").mkdir(parents=True)
    (src / "R" / "paper.pdf").write_bytes(_PDF)
    first = _entry("R/paper.pdf", "artifact", "Paper", attachment="R/paper.pdf")
    run(write_manifest(_manifest(tmp_path, [first], src), c.entity_router, c.layout.vault_root, c.ontology.schemas))
    changed = first.model_copy(update={"source_hash": source_hash(b"v2"), "clean_body": "new body"})
    m2 = Manifest(tmp_path / "man2")
    m2.write_header(ManifestHeader(source_root=str(src)))
    m2.write_entry(changed)
    report = run(write_manifest(m2, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert len(report.updated) == 1
    (doc_path,) = c.layout.vault_root.glob("Docs/*.md")
    doc = frontmatter_io.read(doc_path)
    assert len(doc.frontmatter["attachments"]) == 1
    assert doc.body.strip() == "new body"


def test_non_pdf_and_missing_attachment_fail_validation(tmp_path: Path) -> None:
    c = _components(tmp_path)
    src = tmp_path / "src"
    (src / "R").mkdir(parents=True)
    (src / "R" / "deck.pptx").write_bytes(b"PK")
    m = _manifest(
        tmp_path,
        [
            _entry("R/deck.pptx", "artifact", "Deck", attachment="R/deck.pptx"),
            _entry("R/gone.pdf", "artifact", "Gone", attachment="R/gone.pdf"),
        ],
        source_root=src,
    )
    errors = validate(m.dir, known_kinds=_kinds(c))
    assert any("R/deck.pptx" in e and "PDF" in e for e in errors)
    assert any("R/gone.pdf" in e and "missing" in e for e in errors)


def test_a_deferred_link_becomes_a_vault_link_once_its_target_exists(tmp_path: Path) -> None:
    c = _components(tmp_path)
    a = _entry("Inbox/a.md", "capture", "A").model_copy(update={"clean_body": "See ⟦k:Inbox/b.md|bee⟧ and ⟦k:Inbox/gone.md|gone⟧.\n"})
    b = _entry("Inbox/b.md", "capture", "B")
    run(write_manifest(_manifest(tmp_path, [a, b]), c.entity_router, c.layout.vault_root, c.ontology.schemas))
    bodies = {frontmatter_io.read(p).frontmatter["title"]: frontmatter_io.read(p).body for p in c.layout.vault_root.glob("Inbox/*.md")}
    b_id = next(
        p.stem.split("-", 1)[0] for p in c.layout.vault_root.glob("Inbox/*.md") if frontmatter_io.read(p).frontmatter["title"] == "B"
    )
    assert f"[[capture/{b_id}|bee]]" in bodies["A"]
    assert "`gone`" in bodies["A"]
    assert "⟦" not in bodies["A"]


def test_a_status_whose_condition_needs_a_relation_lands_with_the_relation(tmp_path: Path) -> None:
    c = _components(tmp_path)
    old = _entry("S/old.md", "signal", "Old", relations=[{"name": "superseded_by", "target": "S/new.md"}])
    old.frontmatter.update({"status": "superseded", "date": "2026-08-01"})
    new = _entry("S/new.md", "signal", "New")
    new.frontmatter["date"] = "2026-08-02"
    research = _entry("R/readme.md", "research", "R")
    old.parent_source = new.parent_source = "R/readme.md"
    run(write_manifest(_manifest(tmp_path, [old, new, research]), c.entity_router, c.layout.vault_root, c.ontology.schemas))
    docs = {
        frontmatter_io.read(p).frontmatter["title"]: frontmatter_io.read(p).frontmatter for p in c.layout.vault_root.rglob("signals/*.md")
    }
    assert docs["Old"]["status"] == "superseded"
    assert str(docs["Old"]["superseded_by"]).startswith("[[signal/")


def test_a_status_needing_one_of_several_relations_lands_with_it(tmp_path: Path) -> None:
    c = _components(tmp_path)
    research = _entry("R/readme.md", "research", "R")
    signal = _entry("S/s.md", "signal", "S", parent_source="R/readme.md")
    signal.frontmatter["date"] = "2026-08-01"
    claim = _entry("C/c.md", "claim", "C", parent_source="R/readme.md", relations=[{"name": "counter_evidence", "target": "S/s.md"}])
    claim.frontmatter["status"] = "refuted"
    run(write_manifest(_manifest(tmp_path, [claim, signal, research]), c.entity_router, c.layout.vault_root, c.ontology.schemas))
    (path,) = c.layout.vault_root.rglob("claims/*.md")
    assert frontmatter_io.read(path).frontmatter["status"] == "refuted"


def test_a_required_link_is_written_at_create_after_its_target(tmp_path: Path) -> None:
    c = _components(tmp_path)
    research = _entry("R/readme.md", "research", "R")
    claim = _entry("C/c.md", "claim", "C", parent_source="R/readme.md")
    probe = _entry("P/p.md", "probe", "P", parent_source="R/readme.md", relations=[{"name": "tests", "target": "C/c.md"}])
    run(write_manifest(_manifest(tmp_path, [probe, claim, research]), c.entity_router, c.layout.vault_root, c.ontology.schemas))
    (path,) = c.layout.vault_root.rglob("probes/*.md")
    assert str(frontmatter_io.read(path).frontmatter["tests"]).startswith("['[[claim/")
