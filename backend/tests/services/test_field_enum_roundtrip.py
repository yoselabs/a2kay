"""FieldSpec.enum survives the trip to the ontology `.yml` and back (Change 2, group 2).

The model IS the codec, so "round-trip" is `model_dump` → `model_validate`. What is
pinned here is the pair of policies that a dump flag alone would not give: an absent
`enum` is omitted from the file rather than written as `enum: null`, and a tuple comes
back a tuple rather than the list YAML holds.
"""

from __future__ import annotations

from a2kay.core.schema import EntityType, FieldSpec, IdSpec


def _written(schema: EntityType) -> dict[str, object]:
    return schema.model_dump(mode="json", by_alias=True)


def test_enum_roundtrips_through_the_written_form() -> None:
    schema = EntityType(
        id=IdSpec(type="slug"),
        name="widget",
        file_pattern="Widgets/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="status", type="string", enum=("active", "parked", "done")),),
    )

    reloaded = EntityType.model_validate(_written(schema))

    assert reloaded.fields[0].enum == ("active", "parked", "done")


def test_absent_enum_stays_absent() -> None:
    schema = EntityType(
        id=IdSpec(type="slug"),
        name="widget",
        file_pattern="Widgets/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="title", type="string"),),
    )

    dumped = _written(schema)

    assert "enum" not in dumped["fields"][0]  # type: ignore[index]
    assert EntityType.model_validate(dumped).fields[0].enum is None


def test_a_field_declaration_always_states_what_it_accepts() -> None:
    """`type` and `required` are written even at their defaults: a human reading the
    file should not have to know this module's defaults to know what the field takes."""
    schema = EntityType(id=IdSpec(type="slug"), name="w", file_pattern="W/{slug}.md", shape="leaf", fields=(FieldSpec(name="title"),))

    written_field = _written(schema)["fields"][0]  # type: ignore[index]

    assert written_field == {"name": "title", "type": "string", "required": False}
