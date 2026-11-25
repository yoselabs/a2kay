"""A retired field stays readable and is refused on write; the refusal names its successor (L6, ADR 0075)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.services.retired_fields import refuse_retired_fields
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def test_task_sources_refusal_names_derived_from() -> None:
    with pytest.raises(InvalidArgumentError) as caught:
        refuse_retired_fields("task", {"title": "Send the tide report", "sources": ["conversation/c1"]})
    assert "sources" in str(caught.value)
    assert "derived_from" in str(caught.value)
    assert "derived_from" in (caught.value.hint or "")


@pytest.mark.parametrize("kind, fields", [("task", {"derived_from": ["conversation/c1"]}), ("task", {}), ("source", {"sources": []})])
def test_other_writes_pass(kind: str, fields: dict[str, object]) -> None:
    refuse_retired_fields(kind, fields)


def test_a_retired_field_stays_declared_so_old_tasks_read(tmp_path: Path) -> None:
    schema = build_vault(tmp_path).ontology.schemas["task"]
    names = {f.name for f in schema.fields}
    assert {"sources", "derived_from"} <= names
