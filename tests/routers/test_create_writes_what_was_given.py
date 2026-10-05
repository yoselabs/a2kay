"""A create writes what the caller gave plus what the server writes (kinds-without-templates).

A kind used to have a template that a create merged in: placeholders, a body skeleton, a
starting `status`. The template's `title: "{{ title }}"` rendered a blank title when none
was given, and the blank passed validation. Kinds now have no template: writing advice is
the kind's `guidance`, a starting value is a field's `default`, which the graph records.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.typed_errors import ValidationFailedError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._vault import add_timeline_companion
from tests.conftest import Vault, build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, Vault]:
    v = build_vault(tmp_path)
    router = EntityRouter(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph),
        graph=v.graph,
        instance="kay-test",
    )
    return router, v


def _project(router: EntityRouter, id_: str = "137") -> None:
    asyncio.run(router.create(type_="project", id_=id_, title="Ex"))


def test_a_create_holds_only_what_was_written(tmp_path: Path) -> None:
    router, v = _setup(tmp_path)
    _project(router)
    doc = frontmatter_io.read(v.layout.vault_root / "Projects" / "137-ex" / "README.md")
    assert set(doc.frontmatter) == {"title", "type", "created", "updated"}
    assert doc.body == ""


def test_an_omitted_title_is_refused(tmp_path: Path) -> None:
    router, _v = _setup(tmp_path)
    with pytest.raises(TypeError, match="title"):
        asyncio.run(router.create(type_="project", id_="201"))  # type: ignore[call-arg]


def test_a_blank_title_is_refused(tmp_path: Path) -> None:
    router, v = _setup(tmp_path)
    with pytest.raises(ValidationFailedError, match="required_field"):
        asyncio.run(router.create(type_="project", id_="201", title=""))
    assert not list((v.layout.vault_root / "Projects").glob("201-*"))


def test_a_child_file_carries_no_parent_key(tmp_path: Path) -> None:
    """The parent is where the file sits; a `parent:` key would be a second answer."""
    router, v = _setup(tmp_path)
    _project(router)
    asyncio.run(router.create(type_="artifact", title="Brief", parent="project/137"))
    doc = frontmatter_io.read(v.layout.vault_root / "Projects" / "137-ex" / "artifacts" / "brief.md")
    assert "parent" not in doc.frontmatter
    assert doc.frontmatter["created"] == doc.frontmatter["updated"]


def test_a_companion_timeline_starts_empty(tmp_path: Path) -> None:
    router, v = _setup(tmp_path)
    add_timeline_companion(v.ontology)
    _project(router, "204")
    timeline = frontmatter_io.read(v.layout.vault_root / "Projects" / "204-ex" / "timeline.md")
    assert timeline.body == ""
    assert str(timeline.frontmatter["created"])[:4].isdigit()


def test_a_starting_value_is_the_fields_default(tmp_path: Path) -> None:
    """The file holds no `status`; the graph answers the kind's default."""
    router, v = _setup(tmp_path)
    _project(router)
    created = asyncio.run(router.create(type_="decision", parent="project/137", title="Use DuckDB"))
    doc = frontmatter_io.read(v.layout.vault_root / "Projects" / "137-ex" / "decisions" / "0001-use-duckdb.md")
    assert "status" not in doc.frontmatter
    assert v.graph.props_for(f"kay://entity/{created.ref}")["status"] == ["accepted"]
