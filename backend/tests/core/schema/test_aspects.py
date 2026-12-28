"""An aspect's file: its prefix, its kinds, and which aspects a set of fields attaches (ADR 0042 item 11)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.schema.aspects import attached, parse_aspect, plugin_of, removed_keys, with_aspects
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path

_RAW = {
    "aspect_of": ["person"],
    "fields": [{"name": "stage", "type": "string", "required": True, "default": "cold"}, {"name": "crm.owner", "type": "string"}],
}


def _person() -> EntityType:
    return EntityType(
        id=IdSpec(type="slug"),
        name="person",
        file_pattern="People/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="title"),),
    )


def test_an_aspects_fields_take_the_plugins_prefix_and_are_optional_without_a_default() -> None:
    aspect, findings = parse_aspect("crm.contact", _RAW)
    assert aspect is not None
    assert findings == []
    assert [f.name for f in aspect.fields] == ["crm.stage", "crm.owner"]
    assert not any(f.required or f.default for f in aspect.fields)


def test_an_aspect_file_needs_a_plugin_prefix_and_kinds() -> None:
    assert parse_aspect("contact", _RAW)[0] is None
    aspect, findings = parse_aspect("crm.contact", {"fields": []})
    assert aspect is not None
    assert any("no_aspect_of" in f for f in findings)


def test_an_aspect_attaches_to_a_kind_by_its_bare_name_too() -> None:
    aspect, _ = parse_aspect("crm.contact", {"aspect_of": ["lead"]})
    assert aspect is not None
    assert aspect.attaches_to("lead")
    assert aspect.attaches_to("sales.lead")
    assert not aspect.attaches_to("person")


def test_a_field_two_aspects_declare_is_one_field_held_by_both() -> None:
    first, _ = parse_aspect("crm.contact", _RAW)
    second, _ = parse_aspect("crm.client", {"aspect_of": ["person"], "fields": [{"name": "stage", "type": "string"}]})
    assert first is not None
    assert second is not None
    schema = with_aspects(_person(), [first, second])
    held = {f.name: f.aspects for f in schema.fields if f.aspects}
    assert held == {"crm.stage": ("crm.contact", "crm.client"), "crm.owner": ("crm.contact",)}
    assert attached({"crm.stage": "warm"}, schema) == ["crm.contact", "crm.client"]


def test_clearing_every_field_of_an_aspect_detaches_it() -> None:
    aspect, _ = parse_aspect("crm.contact", _RAW)
    assert aspect is not None
    schema = with_aspects(_person(), [aspect])
    assert attached({"crm.stage": "warm", "crm.owner": ""}, schema) == ["crm.contact"]
    assert attached({"crm.stage": None, "crm.owner": ""}, schema) == []


def test_a_gone_plugins_aspect_stays_listed_while_its_fields_are_held() -> None:
    schema = _person()  # the plugin is gone: no aspect fields in the kind
    held = ["crm.contact"]
    assert attached({"crm.stage": "warm"}, schema, held=held, installed=set()) == ["crm.contact"]
    assert attached({"title": "Robin"}, schema, held=held, installed=set()) == []
    assert attached({"crm.stage": "warm"}, schema, held=held, installed={"crm"}) == []


def test_a_prefixed_key_of_a_plugin_that_is_gone_is_kept_data() -> None:
    assert plugin_of("crm.stage") == "crm"
    assert plugin_of("stage") is None
    assert removed_keys(["title", "crm.stage", "sales.rank"], {"sales"}) == ["crm.stage"]


def test_the_store_loads_aspects_and_names_the_installed_plugins(tmp_path: Path) -> None:
    ontology, aspects = tmp_path / "ontology", tmp_path / "aspects"
    ontology.mkdir()
    aspects.mkdir()
    (ontology / "person.yml").write_text(
        "name: person\nid: {type: slug}\nfile_pattern: People/{slug}.md\nshape: leaf\nwhen_to_use: A person.\n"
        "fields:\n  - name: title\n    type: string\n",
        encoding="utf-8",
    )
    (aspects / "crm.contact.yml").write_text("aspect_of: [person]\nfields:\n  - name: stage\n    type: string\n", encoding="utf-8")
    (aspects / "crm.ghost.yml").write_text("aspect_of: [nobody]\n", encoding="utf-8")
    store = OntologyStore(dir_=ontology, aspects_dir=aspects)
    store.load()
    assert [a.name for a in store.aspects_for("person")] == ["crm.contact"]
    assert "crm.stage" in {f.name for f in store.get("person").fields}
    assert store.installed_plugins() == {"crm"}
    assert "crm.ghost:unknown_kind:nobody" in store.load_findings()
