"""Required-field presence honors field aliases (validation-service spec)."""

from __future__ import annotations

from a2kay.core.schema import FieldSpec, KindSchema, RelationSpec
from a2kay.services.validation import ValidationService, Warning


def _note_schema() -> KindSchema:
    return KindSchema(
        name="note",
        file_pattern="Notes/{slug}.md",
        fields=(
            FieldSpec(name="id", type="string", required=False),
            FieldSpec(name="title", type="string", required=True, aliases=("name",)),
        ),
    )


def _canonical_only_schema() -> KindSchema:
    return KindSchema(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        fields=(
            FieldSpec(name="id", type="string", required=True),
            FieldSpec(name="title", type="string", required=True),
        ),
        required_relations=(RelationSpec(name="timeline", kind="timeline", cardinality="1"),),
    )


def test_alias_present_required_field_does_not_flag() -> None:
    svc = ValidationService()
    svc.register(_note_schema())
    res = svc.validate_entity("note", {"name": "Legacy Idea"}, body="")
    assert Warning(check="required_field", reason="missing:title") not in res.warnings
    assert not any(w.reason == "missing:title" for w in res.warnings)


def test_absent_under_all_keys_still_flags() -> None:
    svc = ValidationService()
    svc.register(_note_schema())
    res = svc.validate_entity("note", {"id": "n1"}, body="")
    assert Warning(check="required_field", reason="missing:title") in res.warnings


def test_canonical_only_kind_unaffected() -> None:
    svc = ValidationService()
    svc.register(_canonical_only_schema())
    # No aliases declared → a `name:` key does NOT satisfy the required `title`.
    res = svc.validate_entity("project", {"id": "p1", "name": "X", "timeline": "t1"}, body="")
    assert Warning(check="required_field", reason="missing:title") in res.warnings
    # And a canonical title still satisfies it.
    ok = svc.validate_entity("project", {"id": "p1", "title": "X", "timeline": "t1"}, body="")
    assert not any(w.reason == "missing:title" for w in ok.warnings)
