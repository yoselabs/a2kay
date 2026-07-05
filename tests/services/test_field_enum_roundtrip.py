"""FieldSpec.enum round-trips through the ontology store YAML codec (Change 2, group 2)."""

from __future__ import annotations

from a2kay.core.schema import EntityType, FieldSpec
from a2kay.services.ontology_store import _from_yaml, _to_yaml


def test_enum_roundtrips_through_yaml_codec() -> None:
    schema = EntityType(
        name="widget",
        file_pattern="Widgets/{slug}.md",
        fields=(FieldSpec(name="status", type="string", enum=("active", "parked", "done")),),
    )
    reloaded = _from_yaml(_to_yaml(schema))
    field = reloaded.fields[0]
    assert field.enum == ("active", "parked", "done")


def test_absent_enum_stays_absent() -> None:
    schema = EntityType(
        name="widget",
        file_pattern="Widgets/{slug}.md",
        fields=(FieldSpec(name="title", type="string"),),
    )
    dumped = _to_yaml(schema)
    assert "enum" not in dumped["fields"][0]
    reloaded = _from_yaml(dumped)
    assert reloaded.fields[0].enum is None
