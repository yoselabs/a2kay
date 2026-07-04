"""FieldSpec.aliases + the shared read-side resolver primitives (ontology-engine spec)."""

from __future__ import annotations

from a2kay.core.schema import FieldSpec, KindSchema, field_present, field_value, label_field


def _title() -> FieldSpec:
    return FieldSpec(name="title", aliases=("name",))


def test_field_value_canonical_wins_over_alias() -> None:
    fs = _title()
    assert field_value({"title": "canonical", "name": "legacy"}, fs) == "canonical"


def test_field_value_first_present_alias() -> None:
    fs = _title()
    assert field_value({"name": "legacy"}, fs) == "legacy"


def test_field_value_declared_order_for_multi_alias() -> None:
    fs = FieldSpec(name="title", aliases=("label", "name"))
    # Both aliases present → first in declared order wins.
    assert field_value({"label": "first", "name": "second"}, fs) == "first"


def test_field_value_none_when_all_absent() -> None:
    fs = _title()
    assert field_value({"other": "x"}, fs) is None


def test_field_present_canonical_key() -> None:
    fs = _title()
    assert field_present({"title": "x"}, fs) is True


def test_field_present_alias_key() -> None:
    fs = _title()
    assert field_present({"name": "x"}, fs) is True


def test_field_present_null_value_still_counts_present() -> None:
    fs = _title()
    # Key existence, not truthiness: `title: null` satisfies presence.
    assert field_present({"title": None}, fs) is True


def test_field_present_false_when_all_absent() -> None:
    fs = _title()
    assert field_present({"other": "x"}, fs) is False


def test_label_field_prefers_title() -> None:
    schema = KindSchema(
        name="note",
        file_pattern="Notes/{slug}.md",
        fields=(FieldSpec(name="id"), FieldSpec(name="title"), FieldSpec(name="display_name")),
    )
    lf = label_field(schema)
    assert lf is not None
    assert lf.name == "title"


def test_label_field_falls_back_to_display_name() -> None:
    schema = KindSchema(
        name="person",
        file_pattern="People/{id}-{slug}/README.md",
        fields=(FieldSpec(name="id"), FieldSpec(name="display_name")),
    )
    lf = label_field(schema)
    assert lf is not None
    assert lf.name == "display_name"


def test_label_field_none_when_neither() -> None:
    schema = KindSchema(
        name="timeline",
        file_pattern="{parent_path}/timeline.md",
        fields=(FieldSpec(name="id"),),
    )
    assert label_field(schema) is None
