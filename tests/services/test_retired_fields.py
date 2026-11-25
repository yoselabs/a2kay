"""A retired field stays readable and is refused on write; the refusal says what to write instead (L6, ADR 0075)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.services.retired_fields import refuse_retired_fields
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def test_task_sources_refusal_names_derived_from(tmp_path: Path) -> None:
    schema = build_vault(tmp_path).ontology.schemas["task"]
    with pytest.raises(InvalidArgumentError) as caught:
        refuse_retired_fields(schema, {"title": "Send the tide report", "sources": ["conversation/c1"]})
    assert "sources" in str(caught.value)
    assert "derived_from" in str(caught.value)
    assert "derived_from" in (caught.value.hint or "")


@pytest.mark.parametrize(("kind", "name"), [("task", "sources"), ("task", "source_action"), ("conversation", "actions_reviewed")])
def test_every_retired_field_is_refused_and_still_declared(tmp_path: Path, kind: str, name: str) -> None:
    schema = build_vault(tmp_path).ontology.schemas[kind]
    assert name in {f.name for f in schema.fields}, "a retired field stays declared so old files read"
    with pytest.raises(InvalidArgumentError):
        refuse_retired_fields(schema, {name: {}})


@pytest.mark.parametrize(("kind", "fields"), [("task", {"derived_from": ["conversation/c1"]}), ("task", {}), ("source", {"sources": []})])
def test_other_writes_pass(tmp_path: Path, kind: str, fields: dict[str, object]) -> None:
    refuse_retired_fields(build_vault(tmp_path).ontology.schemas[kind], fields)
