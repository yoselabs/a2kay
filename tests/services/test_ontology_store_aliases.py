"""FieldSpec.aliases round-trips through the ontology store YAML codec (field aliases, group 2)."""

from __future__ import annotations

from a2kay.core.schema import FieldSpec, KindSchema
from a2kay.services.ontology_store import _from_yaml, _to_yaml


def test_aliases_roundtrip_through_yaml_codec() -> None:
    schema = KindSchema(
        name="note",
        file_pattern="Notes/{slug}.md",
        fields=(FieldSpec(name="title", type="string", aliases=("name",)),),
    )
    dumped = _to_yaml(schema)
    assert dumped["fields"][0]["aliases"] == ["name"]
    reloaded = _from_yaml(dumped)
    assert reloaded.fields[0].aliases == ("name",)


def test_absent_aliases_stays_absent() -> None:
    schema = KindSchema(
        name="note",
        file_pattern="Notes/{slug}.md",
        fields=(FieldSpec(name="title", type="string"),),
    )
    dumped = _to_yaml(schema)
    assert "aliases" not in dumped["fields"][0]
    reloaded = _from_yaml(dumped)
    assert reloaded.fields[0].aliases == ()
