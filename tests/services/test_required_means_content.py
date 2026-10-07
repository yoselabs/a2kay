"""A required field has content (required-means-content).

A required field used to pass whenever its key was present, so a template's blank
`title: ""` produced a saved project with no title, named by its id.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.entity import Entity
from a2kay.core.schema import EntityType, FieldSpec
from a2kay.core.typed_errors import ValidationFailedError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _missing(fields: dict[str, object], *specs: FieldSpec) -> list[str]:
    svc = ValidationService(schemas={"thing": EntityType(name="thing", file_pattern="Things/{slug}.md", shape="leaf", fields=specs)})
    result = svc.validate_entity(Entity(type="thing", id="t", fields=fields))
    return sorted(f.reason for f in (*result.errors, *result.warnings) if f.check == "required_field")


def test_an_empty_title_is_a_missing_title() -> None:
    assert _missing({"title": ""}, FieldSpec(name="title", type="string", required=True)) == ["missing:title"]


def test_whitespace_null_and_empty_collections_are_missing() -> None:
    specs = (
        FieldSpec(name="a", type="string", required=True),
        FieldSpec(name="b", type="string", required=True),
        FieldSpec(name="c", type="list[string]", required=True),
        FieldSpec(name="d", type="object", required=True),
    )
    assert _missing({"a": "  ", "b": None, "c": [], "d": {}}, *specs) == ["missing:a", "missing:b", "missing:c", "missing:d"]


def test_zero_and_false_are_values() -> None:
    specs = (FieldSpec(name="count", type="integer", required=True), FieldSpec(name="done", type="boolean", required=True))
    assert _missing({"count": 0, "done": False}, *specs) == []


def test_a_create_with_a_blank_title_is_refused(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    router = EntityRouter(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph),
        graph=v.graph,
        instance="t",
    )
    with pytest.raises(ValidationFailedError, match="required_field"):
        run(router.create(type_="project", id_="7", title="  "))
    assert not (v.layout.vault_root / "Projects").exists() or not any((v.layout.vault_root / "Projects").iterdir())
