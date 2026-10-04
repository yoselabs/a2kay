"""A K source that produced several entities is refused, never guessed at.

The writer is one-entry-in, one-entity-out — it has never split a file. The fan-out
came from an earlier hand pass: six K sources became several entities each (a
register of rows correctly becomes one ``register_item`` per row), 44 entities in
all. Three places then treat the source path as if it identified one entity:

    build_index()   {k_source: uri}      a dict — keeps the LAST of seventeen
    resolved        {source_path: uri}   same collapse, and `_wire_relations`
                                         reads it back to wire the wrong node
    entry_slug()    hash(source_path)    seventeen entries, one file on disk

None of that is a missing capability; it is a key that is not unique being used as
one. The consequence is silent: an upsert resolves to an arbitrary sibling and
updates the wrong file. So the writer stops and names the source instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.cli.migration_writer import write_manifest
from a2kay.core import frontmatter_io
from a2kay.core.schema import EntityType
from a2kay.core.typed_errors import A2KayError, AmbiguousRefError
from a2kay.services.migration.manifest import Manifest
from a2kay.services.migration.provenance import build_index
from tests._helpers import run
from tests.services.migration.test_writer import _components, _manifest, _note_entry

if TYPE_CHECKING:
    from pathlib import Path

_SOURCE = "Registers/risk-register.md"


def _seed_fanned_out(vault: Path, n: int) -> None:
    """``n`` entities all stamped with the same K source — what the hand pass left."""
    notes = vault / "Notes"
    notes.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        (notes / f"row{i}.md").write_text(
            f"---\nid: row{i}\ntype: note\ntitle: Row {i}\nextra:\n  k_source: {_SOURCE}\n  source_hash: abc\n---\nrow {i}\n",
            encoding="utf-8",
        )


def test_build_index_reports_every_entity_for_a_source(tmp_path: Path) -> None:
    vault = tmp_path / "v"
    _seed_fanned_out(vault, 3)
    index = build_index(vault, {"note": EntityType(name="note", file_pattern="Notes/{slug}.md")})
    assert sorted(index[_SOURCE]) == [
        "kay://entity/note/row0",
        "kay://entity/note/row1",
        "kay://entity/note/row2",
    ], "a dict kept one of three"


def test_the_writer_refuses_a_fanned_out_source_and_names_it(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _seed_fanned_out(c.layout.vault_root, 3)
    entry = _note_entry("row0", body="edited", src=_SOURCE)

    with pytest.raises(A2KayError) as exc:
        run(write_manifest(_manifest(tmp_path, [entry]), c.entity_router, c.layout.vault_root, c.ontology.schemas))

    assert exc.value.code == "ambiguous_ref"
    assert exc.value.details["argument"] == "source"
    assert exc.value.details["text"] == _SOURCE
    assert len(exc.value.details["candidates"]) == 3


def test_a_dry_run_refuses_it_too(tmp_path: Path) -> None:
    """The dry run exists to find exactly this before anything is written."""
    c = _components(tmp_path)
    _seed_fanned_out(c.layout.vault_root, 3)
    with pytest.raises(AmbiguousRefError):
        run(
            write_manifest(
                _manifest(tmp_path, [_note_entry("row0", src=_SOURCE)]),
                c.entity_router,
                c.layout.vault_root,
                c.ontology.schemas,
                dry_run=True,
            )
        )


def test_nothing_is_written_when_a_source_is_ambiguous(tmp_path: Path) -> None:
    c = _components(tmp_path)
    vault = c.layout.vault_root
    _seed_fanned_out(vault, 3)
    before = (vault / "Notes" / "row0.md").read_text()

    with pytest.raises(AmbiguousRefError):
        run(
            write_manifest(
                _manifest(tmp_path, [_note_entry("row0", body="edited", src=_SOURCE)]), c.entity_router, vault, c.ontology.schemas
            )
        )

    assert (vault / "Notes" / "row0.md").read_text() == before


def test_one_source_one_entity_still_upserts(tmp_path: Path) -> None:
    """The guard must not refuse the ordinary case."""
    c = _components(tmp_path)
    vault = c.layout.vault_root
    entry = _note_entry("solo")
    run(write_manifest(_manifest(tmp_path, [entry]), c.entity_router, vault, c.ontology.schemas))
    again = _note_entry("solo", body="revised")
    report = run(write_manifest(_manifest(tmp_path, [again]), c.entity_router, vault, c.ontology.schemas))
    assert report.counts["updated"] == 1
    assert "revised" in frontmatter_io.read(vault / "Notes" / "solo.md").body


def test_a_manifest_holds_one_entry_per_source_by_construction(tmp_path: Path) -> None:
    """`entry_slug` names the file after the source alone, so a fan-out cannot be
    written down — the second entry replaces the first rather than joining it.

    Not guarded at this level on purpose: a second entry for one source is
    indistinguishable from a REGENERATED one, and refusing would break replaying the
    prep pass over a changed source. The writer refuses the source instead, where the
    vault says how many entities really carry it.
    """
    m = Manifest(tmp_path / "man")
    m.write_entry(_note_entry("row0", src=_SOURCE))
    m.write_entry(_note_entry("row1", src=_SOURCE))
    entries = m.read_entries()
    assert len(entries) == 1
    assert entries[0].frontmatter["slug"] == "row1"
