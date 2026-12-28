from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.files import frontmatter_io
from a2kay.core.typed_errors import InvalidArgumentError, ValidationFailedError
from tests._helpers import decider
from tests._vault import add_timeline_companion

if TYPE_CHECKING:
    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


def _project(router: EntityRouter, id_: str = "137") -> None:
    asyncio.run(router.create(type_="project", id_=id_, title="Ex", body="Notes.\n"))


def test_a_create_holds_only_what_was_written(vault: Vault) -> None:
    router, v = vault.entity_router(), vault
    _project(router)
    doc = frontmatter_io.read(v.layout.vault_root / "Projects" / "137-ex" / "README.md")
    assert set(doc.frontmatter) == {"title", "type", "created", "updated"}
    assert doc.body == "Notes.\n"


def test_an_omitted_title_is_refused(vault: Vault) -> None:
    router, _v = vault.entity_router(), vault
    with pytest.raises(InvalidArgumentError, match="title"):
        asyncio.run(router.create(type_="project", id_="201", body="Notes.\n"))  # type: ignore[call-arg]


def test_a_blank_title_is_refused(vault: Vault) -> None:
    router, v = vault.entity_router(), vault
    with pytest.raises(ValidationFailedError, match="required_field"):
        asyncio.run(router.create(type_="project", id_="201", title="", body="Notes.\n"))
    assert not list((v.layout.vault_root / "Projects").glob("201-*"))


def test_a_child_file_carries_no_parent_key(vault: Vault) -> None:
    router, v = vault.entity_router(), vault
    _project(router)
    asyncio.run(router.create(type_="doc", title="Brief", parent="project/137"))
    doc = frontmatter_io.read(v.layout.vault_root / "Projects" / "137-ex" / "docs" / "brief.md")
    assert "parent" not in doc.frontmatter
    assert doc.frontmatter["created"] == doc.frontmatter["updated"]


def test_a_companion_timeline_starts_empty(vault: Vault) -> None:
    router, v = vault.entity_router(), vault
    add_timeline_companion(v.ontology)
    _project(router, "204")
    timeline = frontmatter_io.read(v.layout.vault_root / "Projects" / "204-ex" / "timeline.md")
    assert timeline.body == ""
    assert str(timeline.frontmatter["created"])[:4].isdigit()


def test_a_starting_value_is_the_fields_default(vault: Vault) -> None:
    router, v = vault.entity_router(), vault
    _project(router)
    created = asyncio.run(
        router.create(type_="decision", fields=decider(router), parent="project/137", title="Use DuckDB", body="Notes.\n")
    )
    doc = frontmatter_io.read(v.layout.vault_root / "Projects" / "137-ex" / "decisions" / "0001-use-duckdb.md")
    assert "status" not in doc.frontmatter
    assert v.graph.props_for(f"kay://entity/{created.ref}")["status"] == ["accepted"]
