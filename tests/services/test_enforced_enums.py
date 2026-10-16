"""A value outside a field's enum is refused (ontology-v2 D9).

It used to be a `type_coerce` warning: a status nobody declared was written, and the
reader side (what is open, what was refuted) could not trust the field.
"""

from __future__ import annotations

from a2kay.core.entity import Entity
from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.validation import ValidationService

_KIND = EntityType(
    id=IdSpec(type="slug"),
    name="thing",
    file_pattern="Things/{slug}.md",
    shape="leaf",
    fields=(
        FieldSpec(name="status", type="string", enum=("open", "done")),
        FieldSpec(name="colour", type="string", enum=("red", "blue")),
        FieldSpec(name="tags", type="list[string]"),
    ),
)


def _errors(fields: dict[str, object]) -> list[tuple[str, str]]:
    result = ValidationService(schemas={"thing": _KIND}).validate_entity(Entity(type="thing", id="t", fields=fields))
    return [(f.check, f.reason) for f in result.errors]


def test_a_status_outside_the_enum_is_refused() -> None:
    result = ValidationService(schemas={"thing": _KIND}).validate_entity(Entity(type="thing", id="t", fields={"status": "validated"}))
    assert result.severity == "block"
    errors = [(f.check, f.reason) for f in result.errors]
    assert [check for check, _ in errors] == ["invalid_status"]
    assert "validated" in errors[0][1]
    assert "open" in errors[0][1]


def test_a_declared_value_passes() -> None:
    assert _errors({"status": "done", "colour": "red"}) == []


def test_a_wrong_type_is_still_type_coerce() -> None:
    result = ValidationService(schemas={"thing": _KIND}).validate_entity(Entity(type="thing", id="t", fields={"tags": 3}))
    assert [f.check for f in result.warnings] == ["type_coerce"]
