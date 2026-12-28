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
    schema = EntityType(id=IdSpec(type="slug"), name="w", file_pattern="W/{slug}.md", shape="leaf", fields=(FieldSpec(name="title"),))

    written_field = _written(schema)["fields"][0]  # type: ignore[index]

    assert written_field == {"name": "title", "type": "string", "required": False}
