"""The file storage's one answer to "which entity is this file?" (ADR 0036, ADR 0032)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType
from a2kay.core.uri import EntityURI
from a2kay.core.vault_placement import infer_shape
from a2kay.services.files.identity import identify
from a2kay.services.files.walk import read_entity

if TYPE_CHECKING:
    from pathlib import Path

_SCHEMAS = {
    "project": EntityType(name="project", file_pattern="Projects/{id:03}-{slug}/README.md", shape="container"),
    "note": EntityType(name="note", file_pattern="Notes/{slug}.md", shape="leaf"),
    "decision": EntityType(name="decision", file_pattern="{parent_path}/decisions/{n:04}-{slug}.md", shape="leaf"),
}


@pytest.mark.parametrize(
    ("path", "frontmatter", "id_"),
    [
        pytest.param("Projects/085-acme/README.md", {}, "85", id="the_name_holds_the_id"),
        pytest.param("Projects/075-fabrikam/README.md", {"id": 61}, "75", id="the_folder_wins_over_a_disagreeing_frontmatter_id"),
    ],
)
def test_the_name_holds_the_id_of_a_numbered_kind(path: str, frontmatter: dict[str, object], id_: str) -> None:
    got = identify(path, frontmatter, _SCHEMAS)
    assert got is not None
    assert (got.type, got.id, got.uri) == ("project", id_, EntityURI(type="project", id=id_))


def test_a_slug_named_kind_takes_its_id_from_frontmatter_then_the_slug() -> None:
    renamed = identify("Notes/price-ideas.md", {"id": "pricing-ideas"}, _SCHEMAS)
    fresh = identify("Notes/price-ideas.md", {}, _SCHEMAS)
    assert renamed is not None
    assert fresh is not None
    assert renamed.id == "pricing-ideas"
    assert fresh.id == "price-ideas"


def test_a_position_is_never_the_id() -> None:
    got = identify("Projects/085-acme/decisions/0003-use-duckdb.md", {"id": 42}, _SCHEMAS)
    assert got is not None
    assert (got.type, got.id) == ("decision", "42")
    assert got.captures["n"] == "0003"


@pytest.mark.parametrize("registration", [("loose", "tight"), ("tight", "loose")])
def test_the_most_specific_pattern_wins_whatever_the_registration_order(registration: tuple[str, str]) -> None:
    patterns = {"loose": "Items/{slug}.md", "tight": "Items/{id}-{slug}.md"}
    schemas = {name: EntityType(name=name, file_pattern=patterns[name], shape=infer_shape(patterns[name])) for name in registration}
    got = identify("Items/7-thing.md", {}, schemas)
    assert got is not None
    assert (got.type, got.captures) == ("tight", {"id": "7", "slug": "thing"})


def test_a_declared_type_decides_when_its_own_pattern_matches() -> None:
    schemas = {
        "loose": EntityType(name="loose", file_pattern="Items/{slug}.md", shape="leaf"),
        "tight": EntityType(name="tight", file_pattern="Items/{id}-{slug}.md", shape="leaf"),
    }
    declared = identify("Items/7-thing.md", {"type": "loose"}, schemas)
    path_only = identify("Items/7-thing.md", {}, schemas)
    assert declared is not None
    assert path_only is not None
    assert (declared.type, path_only.type) == ("loose", "tight")


def test_a_file_no_kind_places_is_not_an_entity() -> None:
    assert identify("Scratch/todo.md", {}, _SCHEMAS) is None


def test_reading_a_file_gives_the_domain_entity(tmp_path: Path) -> None:
    folder = tmp_path / "Projects" / "085-acme"
    folder.mkdir(parents=True)
    (folder / "README.md").write_text("---\ntype: project\ntitle: Acme\n---\nhello\n")
    entity = read_entity(tmp_path, "Projects/085-acme/README.md", _SCHEMAS)
    assert entity is not None
    assert entity.meta is not None
    assert (entity.type, entity.id, entity.meta.uri) == ("project", "85", "kay://entity/project/85")
    assert (entity.title, entity.body) == ("Acme", "hello\n")
    assert entity.meta.version


def test_an_unreadable_file_is_skipped_not_raised(tmp_path: Path) -> None:
    (tmp_path / "Notes").mkdir()
    (tmp_path / "Notes" / "broken.md").write_text("---\ntitle: [unclosed\n---\n")
    assert read_entity(tmp_path, "Notes/broken.md", _SCHEMAS) is None
    assert read_entity(tmp_path, "Notes/missing.md", _SCHEMAS) is None
