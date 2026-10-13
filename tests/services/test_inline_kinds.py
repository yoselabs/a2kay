"""Inline kinds: stored inside their owner's frontmatter, declared in YAML (ADR 0038)."""

from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, FieldSpec
from a2kay.core.typed_errors import A2KayError
from a2kay.services.ontology_store import CORE_KINDS, OntologyStore

_PERSON = (
    "name: person\nfile_pattern: People/{slug}/README.md\nshape: container\nwhen_to_use: A person.\n"
    "fields:\n  - name: statements\n    type: list[statement]\n"
)


#: The test-only `statement` inline kind (ontology-v2 removed it from the kernel plugin).
_STATEMENT = (Path(__file__).parents[1] / "fixture_kinds" / "statement.yml").read_text(encoding="utf-8")


def _store(tmp_path: Path, *kinds: tuple[str, str]) -> OntologyStore:
    for name, text in kinds:
        (tmp_path / f"{name}.yml").write_text(text, encoding="utf-8")
    store = OntologyStore(dir_=tmp_path)
    store.load()
    return store


def test_an_inline_kind_loads_from_its_definition(tmp_path: Path) -> None:
    assert "statement" not in _store(tmp_path / "bare").inline_kinds  # not core: the engine names it nowhere
    store = _store(tmp_path, ("statement", _STATEMENT))
    assert "statement" not in CORE_KINDS
    statement = store.inline_kinds["statement"]
    assert statement.key == "content"
    assert {f.name for f in statement.fields} == {"id", "content", "link", "evidence", "rejected_evidence", "citations", "attributed_to"}
    assert "statement" not in store.schemas  # never a file kind


def test_owning_field_carries_the_inline_kind_fields(tmp_path: Path) -> None:
    store = _store(tmp_path, ("statement", _STATEMENT), ("person", _PERSON))
    field = next(f for f in store.get("person").fields if f.name == "statements")
    assert field.node_kind == "statement"
    assert field.item_key == "content"
    assert {f.name for f in field.fields or ()} == {"id", "content", "link", "evidence", "rejected_evidence", "citations", "attributed_to"}


def test_the_expansion_is_not_written_back(tmp_path: Path) -> None:
    store = _store(tmp_path, ("statement", _STATEMENT), ("person", _PERSON))
    store.upsert(store.get("person"))
    text = (tmp_path / "person.yml").read_text(encoding="utf-8")
    assert "type: list[statement]" in text
    assert "evidence" not in text
    assert "content" not in text


def test_a_vault_may_override_the_inline_kind(tmp_path: Path) -> None:
    claim = (
        "name: statement\nstorage: inline\nkey: text\nwhen_to_use: A claim.\n"
        "fields:\n  - name: text\n    type: string\n    required: true\n"
    )
    store = _store(tmp_path, ("statement", claim), ("person", _PERSON))
    field = next(f for f in store.get("person").fields if f.name == "statements")
    assert field.item_key == "text"


def test_an_unknown_inline_kind_is_a_load_finding(tmp_path: Path) -> None:
    store = _store(tmp_path, ("person", _PERSON.replace("list[statement]", "list[claim]")))
    assert any("claim" in f for f in store.load_findings())


def test_upserting_a_field_of_an_unknown_inline_kind_is_refused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    kind = EntityType(name="note", file_pattern="Notes/{slug}.md", shape="leaf", fields=(FieldSpec(name="claims", type="list[claim]"),))
    with pytest.raises(A2KayError) as exc:
        store.upsert(kind)
    assert exc.value.code == "ontology_invalid"


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(
            {"name": "claim", "storage": "inline", "key": "text", "when_to_use": "x", "fields": [{"name": "text"}]},
            id="an-inline-kind-without-a-file-pattern",
        ),
        pytest.param(
            {
                "name": "person",
                "file_pattern": "People/{slug}/README.md",
                "shape": "container",
                "when_to_use": "x",
                "fields": [
                    {"name": "employer", "type": "list[link[company]]"},
                    {"name": "statements", "type": "list[statement]"},
                    {"name": "strength", "type": "enum[asserted < documented]", "default": "documented"},
                ],
            },
            id="the-new-field-grammar",
        ),
    ],
)
def test_meta_schema_accepts(raw: dict[str, object]) -> None:
    assert validate_type_definition(raw) == []


@pytest.mark.parametrize(
    ("raw", "named"),
    [
        pytest.param(
            {"name": "claim", "storage": "inline", "key": "nope", "when_to_use": "x", "fields": [{"name": "text"}]},
            "key",
            id="requires-the-key-to-be-a-field",
        ),
        pytest.param(
            {"name": "t", "file_pattern": "T/{slug}.md", "shape": "leaf", "when_to_use": "x", "fields": [{"name": "f", "type": "link[]"}]},
            "link[]",
            id="names-a-malformed-type",
        ),
        pytest.param(
            {
                "name": "t",
                "file_pattern": "T/{slug}.md",
                "shape": "leaf",
                "when_to_use": "x",
                "fields": [{"name": "s", "type": "enum[a < b]", "default": "c"}],
            },
            "default",
            id="refuses-a-default-outside-the-enum",
        ),
    ],
)
def test_meta_schema_names_what_is_wrong(raw: dict[str, object], named: str) -> None:
    assert any(named in r for r in validate_type_definition(raw))


@pytest.mark.parametrize(
    ("key", "value", "replacement"),
    [("supports_statements", True, "list[statement]"), ("default_strength", "documented", "default")],
)
def test_the_old_claim_keys_name_their_replacement(key: str, value: object, replacement: str) -> None:
    raw = {"name": "t", "file_pattern": "T/{slug}.md", "shape": "leaf", "when_to_use": "x", key: value}
    reasons = validate_type_definition(raw)
    assert any(key in r and replacement in r for r in reasons), reasons
