"""The file storage parses a file into the domain entity (entity-is-fields-and-meta D1, D2, D4)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from a2kay.core.entity import AttachmentEntry, AttachmentProjection
from a2kay.core.files import file_pattern as fp
from a2kay.core.files import frontmatter_io
from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.uri import EntityURI
from a2kay.vaultfiles.parse import parse

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.entity import Entity

_SCHEMAS = {
    "project": EntityType(id=IdSpec(type="number"), name="project", file_pattern="Projects/{id:03}-{slug}/README.md", shape="container"),
    "stage": EntityType(id=IdSpec(type="slug"), name="stage", file_pattern="{parent_path}/stages/{slug}/README.md", shape="container"),
    "decision": EntityType(
        id=IdSpec(type="number"), name="decision", file_pattern="{parent_path}/decisions/{id:04}-{slug}.md", shape="leaf"
    ),
    "doc": EntityType(id=IdSpec(type="slug"), name="doc", file_pattern="{parent_path}/docs/{slug}.md", shape="leaf"),
}

#: A kind whose children sit in the container's own folder, beside its README.
_LISTS = {
    "list": EntityType(id=IdSpec(type="slug"), name="list", file_pattern="Lists/{slug}/README.md", shape="container"),
    "item": EntityType(id=IdSpec(type="number"), name="item", file_pattern="{parent_path}/{id:04}-{slug}.md", shape="leaf"),
}


def _write(vault: Path, rel: str, text: str) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _parse(vault: Path, rel: str) -> Entity:
    entity = parse(vault, rel, frontmatter_io.read(vault / rel), _SCHEMAS)
    assert entity is not None
    return entity


def test_server_owned_keys_become_meta_and_the_rest_are_fields(tmp_path: Path) -> None:
    _write(tmp_path, "Projects/085-acme/README.md", "---\ntitle: Acme\n---\n")
    _write(
        tmp_path,
        "Projects/085-acme/docs/scan.md",
        "---\n"
        "type: doc\n"
        "id: scan\n"
        "created: '2026-01-02T03:04:05Z'\n"
        "updated: '2026-02-03T04:05:06Z'\n"
        "attachments:\n"
        "- {name: scan.pdf, media_type: application/pdf, size: 3, sha256: abc, role: source,\n"
        "   projection: {status: done, file: scan.pdf.md, engine: pymupdf4llm, fidelity: high}}\n"
        "title: Scan\n"
        "status: final\n"
        "---\nbody\n",
    )

    entity = _parse(tmp_path, "Projects/085-acme/docs/scan.md")

    assert (entity.type, entity.id) == ("doc", "scan")
    assert entity.fields == {"title": "Scan", "status": "final"}
    assert entity.body == "body\n"
    assert entity.meta is not None
    assert entity.meta.uri == "kay://entity/doc/scan"
    assert entity.meta.created == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert entity.meta.updated == datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)
    projection = AttachmentProjection(status="done", file="scan.pdf.md", engine="pymupdf4llm", fidelity="high")
    assert entity.meta.attachments == [
        AttachmentEntry(name="scan.pdf", media_type="application/pdf", size=3, sha256="abc", role="source", projection=projection)
    ]


_ACME = {"Projects/085-acme/README.md": "---\ntitle: Acme\n---\n"}


@pytest.mark.parametrize(
    ("files", "rel", "parent"),
    [
        pytest.param(
            {**_ACME, "Projects/085-acme/decisions/0001-use-duckdb.md": "---\nid: '7'\ntitle: Use DuckDB\n---\n"},
            "Projects/085-acme/decisions/0001-use-duckdb.md",
            EntityURI(type="project", id="85"),
            id="a_decision_under_a_project_knows_its_parent",
        ),
        pytest.param(
            {
                **_ACME,
                "Projects/085-acme/stages/discovery/README.md": "---\nid: disco\ntitle: Discovery\n---\n",
                "Projects/085-acme/stages/discovery/docs/notes.md": "---\ntitle: Notes\n---\n",
            },
            "Projects/085-acme/stages/discovery/docs/notes.md",
            EntityURI(type="stage", id="disco"),
            id="a_nested_container_is_the_parent",
        ),
        pytest.param(_ACME, "Projects/085-acme/README.md", None, id="a_top_level_entity_has_no_parent"),
        pytest.param(
            {"Projects/085-acme/decisions/0001-x.md": "---\nid: '7'\ntitle: X\n---\n"},
            "Projects/085-acme/decisions/0001-x.md",
            None,
            id="a_file_with_no_container_on_disk_has_no_parent",
        ),
    ],
)
def test_the_parent_is_the_container_on_disk(tmp_path: Path, files: dict[str, str], rel: str, parent: EntityURI | None) -> None:
    for path, text in files.items():
        _write(tmp_path, path, text)

    assert _parse(tmp_path, rel).parent == parent


def test_a_stale_parent_key_is_neither_a_field_nor_the_parent(tmp_path: Path) -> None:
    _write(tmp_path, "Projects/085-acme/README.md", "---\ntitle: Acme\n---\n")
    _write(tmp_path, "Projects/085-acme/decisions/0001-x.md", "---\nid: '7'\ntitle: X\nparent: project/12\n---\n")

    entity = _parse(tmp_path, "Projects/085-acme/decisions/0001-x.md")

    assert "parent" not in entity.fields
    assert entity.parent == EntityURI(type="project", id="85")


def test_finding_the_parent_opens_only_files_a_container_kind_could_be(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A list's items sit in its folder and sort before its README: each one used to open every sibling to find it."""
    _write(tmp_path, "Lists/groceries/README.md", "---\ntitle: Groceries\n---\n")
    for k in range(1, 41):
        _write(tmp_path, f"Lists/groceries/{k:04d}-item-{k}.md", f"---\nid: '{k}'\ntitle: Item {k}\n---\n")
    rel = "Lists/groceries/0020-item-20.md"
    doc = frontmatter_io.read(tmp_path / rel)
    opened: list[str] = []
    real = frontmatter_io.read
    monkeypatch.setattr(frontmatter_io, "read", lambda path: (opened.append(path.name), real(path))[1])

    entity = parse(tmp_path, rel, doc, _LISTS)

    assert entity is not None
    assert entity.parent == EntityURI(type="list", id="groceries")
    assert opened == ["README.md"]


def test_a_container_with_a_fixed_file_name_is_found_without_matching_its_siblings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The README is named by its kind's pattern, so a folder of 500 items costs one look, not 500 pattern matches."""
    _write(tmp_path, "Lists/groceries/README.md", "---\ntitle: Groceries\n---\n")
    for k in range(1, 41):
        _write(tmp_path, f"Lists/groceries/{k:04d}-item-{k}.md", f"---\nid: '{k}'\ntitle: Item {k}\n---\n")
    rel = "Lists/groceries/0020-item-20.md"
    doc = frontmatter_io.read(tmp_path / rel)
    matched: list[str] = []
    real = fp.reverse_match
    monkeypatch.setattr(fp, "reverse_match", lambda pattern, path: (matched.append(path), real(pattern, path))[1])

    entity = parse(tmp_path, rel, doc, _LISTS)

    assert entity is not None
    assert entity.parent == EntityURI(type="list", id="groceries")
    assert {path for path in matched if path != rel} == {"Lists/groceries/README.md"}
