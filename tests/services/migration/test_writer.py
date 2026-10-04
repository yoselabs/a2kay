"""Deterministic writer: idempotent upsert, provenance, skip, resume, relations."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.cli.migration_writer import write_manifest
from a2kay.core import frontmatter_io
from a2kay.core.schema import FieldSpec
from a2kay.services.migration.manifest import Entry, Manifest, source_hash
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _components(tmp_path: Path, pack: str = "kernel"):
    return init_and_build("mig", vault_root=tmp_path / "v", config_root=tmp_path / "c", pack=pack)


def _note_entry(slug: str, body: str = "hello", src: str | None = None) -> Entry:
    sp = src or f"Inbox/{slug}.md"
    return Entry(
        source_path=sp,
        source_hash=source_hash(body.encode("utf-8")),
        target_kind="note",
        id=None,
        frontmatter={"title": slug.title(), "slug": slug},
        clean_body=body,
        relations=[],
        action="create",
    )


def _manifest(tmp_path: Path, entries: list[Entry]) -> Manifest:
    m = Manifest(tmp_path / "man")
    for e in entries:
        m.write_entry(e)
    return m


def _count_notes(vault: Path) -> int:
    return len(list((vault / "Notes").glob("*.md"))) if (vault / "Notes").exists() else 0


def test_fresh_vault_creates_all(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_note_entry("a"), _note_entry("b"), _note_entry("c")])
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert len(report.created) == 3
    assert report.updated == [] and report.skipped == []
    assert _count_notes(c.layout.vault_root) == 3


def test_second_run_creates_no_dupes(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_note_entry("a"), _note_entry("b")])
    run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    before = _count_notes(c.layout.vault_root)
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert _count_notes(c.layout.vault_root) == before  # no new entities
    assert report.created == []
    assert len(report.skipped) == 2  # unchanged source_hash → skip


def test_provenance_is_stamped(tmp_path: Path) -> None:
    c = _components(tmp_path)
    e = _note_entry("a")
    run(write_manifest(_manifest(tmp_path, [e]), c.entity_router, c.layout.vault_root, c.ontology.schemas))
    doc = frontmatter_io.read(c.layout.vault_root / "Notes" / "a.md")
    # `k_source` is the vault's name for this (migration-runbook D10), kept under `extra`:
    # provenance no kind declares (strict-kind-fields). Top-level until 2026-10-01.
    assert doc.frontmatter["extra"]["k_source"] == e.source_path
    assert doc.frontmatter["extra"]["source_hash"] == e.source_hash
    assert "k_source" not in doc.frontmatter
    assert "source_path" not in doc.frontmatter


def test_edited_source_updates_in_place(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_note_entry("a", body="first")])
    run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    # New manifest for the same source_path, changed body+hash.
    m2 = _manifest(tmp_path / "r2", [_note_entry("a", body="second")])
    report = run(write_manifest(m2, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert len(report.updated) == 1 and report.created == []
    assert _count_notes(c.layout.vault_root) == 1  # updated in place, no dupe
    doc = frontmatter_io.read(c.layout.vault_root / "Notes" / "a.md")
    assert doc.body.strip() == "second"


def test_all_skip_run_publishes_no_change(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_note_entry("a")])
    run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    seen: list = []
    c.events.subscribe(seen.append)
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert report.skipped == ["Inbox/a.md"]
    assert seen == []  # no writes → no ChangeEvent


def test_resume_after_partial_failure(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_note_entry("a"), _note_entry("b"), _note_entry("d")])
    calls = {"n": 0}
    real_create = c.entity_router.create

    async def flaky_create(**kw):
        calls["n"] += 1
        if calls["n"] == 2:  # fail the second create
            msg = "boom"
            raise RuntimeError(msg)
        return await real_create(**kw)

    c.entity_router.create = flaky_create
    with pytest.raises(RuntimeError):
        run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert _count_notes(c.layout.vault_root) == 1  # only the first committed

    c.entity_router.create = real_create
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert _count_notes(c.layout.vault_root) == 3  # resumed to completion
    assert len(report.skipped) == 1 and len(report.created) == 2


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_note_entry("a"), _note_entry("b")])
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas, dry_run=True))
    assert len(report.created) == 2
    assert _count_notes(c.layout.vault_root) == 0  # nothing written


def test_dry_run_after_real_run_is_all_skip(tmp_path: Path) -> None:
    c = _components(tmp_path)
    m = _manifest(tmp_path, [_note_entry("a"), _note_entry("b")])
    run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas, dry_run=True))
    assert len(report.skipped) == 2 and report.created == [] and report.updated == []


def test_relations_wire_after_all_nodes_exist(tmp_path: Path) -> None:
    c = _components(tmp_path)
    note = c.ontology.get("note")
    c.ontology.upsert(note.model_copy(update={"fields": (*note.fields, FieldSpec(name="see_also", type="list[link[note]]"))}))
    # A forward reference: note A links to note B that appears later in the manifest.
    a = _note_entry("alpha")
    a.relations = [{"name": "see_also", "target": "Inbox/beta.md"}]
    b = _note_entry("beta")
    m = _manifest(tmp_path, [a, b])
    report = run(write_manifest(m, c.entity_router, c.layout.vault_root, c.ontology.schemas))
    assert len(report.created) == 2
    # Both entities exist; the forward-referenced target resolved to a real uri.
    doc = frontmatter_io.read(c.layout.vault_root / "Notes" / "alpha.md")
    assert doc.frontmatter.get("see_also") == ["[[note/beta|Beta]]"]
