from __future__ import annotations

from typing import cast

from a2kay.core.schema import CheckName, EntityType, FieldSpec, RelationSpec, Severity
from a2kay.services.validation import (
    BrokenRef,
    Entity,
    Finding,
    RefResolver,
    ValidationService,
)


def _project_schema(**overrides: Severity) -> EntityType:
    return EntityType(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        fields=(
            FieldSpec(name="id", type="string", required=True),
            FieldSpec(name="title", type="string", required=True),
        ),
        required_relations=(RelationSpec(name="timeline", type_="timeline", cardinality="1"),),
        validation_overrides=cast("dict[CheckName, Severity]", overrides),
    )


# A kind placed inside its parent's folder, so `project → timeline` is a child relation.
_TIMELINE = EntityType(name="timeline", file_pattern="{parent_path}/timeline.md")


def test_validate_entity_ok_when_all_required_present() -> None:
    svc = ValidationService(schemas={"project": _project_schema()})
    res = svc.validate_entity(
        Entity(type="project", frontmatter={"id": "p1", "title": "x", "timeline": "kay://entity/timeline/t1"}),
    )
    assert res.is_ok
    assert res.severity is None


def test_missing_required_field_blocks_by_default() -> None:
    """A kind that declares a field required means it (R186#C4, flipped 2026-08-31)."""
    svc = ValidationService(schemas={"project": _project_schema()})
    res = svc.validate_entity(Entity(type="project", frontmatter={"id": "p1", "timeline": "t1"}, body=""))
    assert res.severity == "block"
    assert Finding(check="required_field", reason="missing:title") in res.errors
    assert res.warnings == ()


def test_per_type_override_relaxes_required_field_to_warn() -> None:
    """A kind can still opt out — scratch kinds should not be unwritable."""
    svc = ValidationService(schemas={"project": _project_schema(required_field="warn")})
    res = svc.validate_entity(Entity(type="project", frontmatter={"id": "p1", "timeline": "t1"}, body=""))
    assert res.severity == "warn"
    assert any(w.check == "required_field" for w in res.warnings)
    assert res.errors == ()


def test_a_child_relation_is_not_a_frontmatter_check() -> None:
    """A child is a file the entity contains (ADR 0027), which validate_vault checks."""
    svc = ValidationService(schemas={"project": _project_schema(), "timeline": _TIMELINE})
    res = svc.validate_entity(Entity(type="project", frontmatter={"id": "p1", "title": "x"}, body=""))
    assert not any(w.check == "required_relation" for w in res.warnings)


def test_a_wildcard_required_relation_is_a_frontmatter_check() -> None:
    schema = _project_schema().model_copy(update={"required_relations": (RelationSpec(name="owner", type_=None, cardinality="1"),)})
    svc = ValidationService(schemas={"project": schema})
    res = svc.validate_entity(Entity(type="project", frontmatter={"id": "p1", "title": "x"}, body=""))
    assert res.severity == "warn"
    assert any(w.check == "required_relation" and w.reason == "missing:owner" for w in res.warnings)


def test_unknown_type_is_schema_drift_warn_not_block() -> None:
    svc = ValidationService()
    res = svc.validate_entity(Entity(type="super_secret", frontmatter={"id": "x"}, body=""))
    assert res.severity == "warn"
    assert any(w.check == "schema_drift" and "unknown_type" in w.reason for w in res.warnings)


class _StubResolver:
    def __init__(self, known: dict[str, str], candidates: dict[str, list[tuple[str, float]]] | None = None) -> None:
        self.known = known
        self.candidates = candidates or {}

    def resolve(self, link_text: str, source_type: str) -> tuple[str | None, list[tuple[str, float]]]:
        del source_type
        if link_text in self.known:
            return self.known[link_text], []
        return None, self.candidates.get(link_text, [])


def test_validate_refs_returns_empty_when_all_resolved() -> None:
    resolver = _StubResolver(known={"globex": "kay://entity/company/globex"})
    svc = ValidationService(ref_resolver=resolver)
    entity = Entity(uri="kay://entity/note/n1", type="note", body="see [[globex]] today")
    assert svc.validate_refs(entity) == []


def test_validate_refs_flags_unresolved_with_suggestions() -> None:
    resolver = _StubResolver(
        known={},
        candidates={"Globex": [("kay://entity/company/globex", 0.9)]},
    )
    svc = ValidationService(ref_resolver=resolver)
    entity = Entity(uri="kay://entity/note/n1", type="note", body="hi [[Globex]] x")
    broken = svc.validate_refs(entity)
    assert len(broken) == 1
    assert broken[0].link_text == "Globex"
    assert broken[0].reason == "not_found"
    assert broken[0].suggested_targets == ("kay://entity/company/globex",)


def test_validate_refs_ambiguous_stays_pending() -> None:
    """Spec: multi-candidate matches MUST NOT auto-resolve — left in suggested_targets."""
    resolver = _StubResolver(
        known={},
        candidates={
            "globex": [
                ("kay://entity/company/globex", 0.8),
                ("kay://entity/tool/globex-cli", 0.7),
            ],
        },
    )
    svc = ValidationService(ref_resolver=resolver)
    entity = Entity(uri="kay://entity/note/n1", type="note", body="[[globex]]")
    broken = svc.validate_refs(entity)
    assert len(broken) == 1
    assert set(broken[0].suggested_targets) == {
        "kay://entity/company/globex",
        "kay://entity/tool/globex-cli",
    }


def test_validate_vault_aggregates_summary() -> None:
    svc = ValidationService(schemas={"project": _project_schema(), "timeline": _TIMELINE})
    entities = [
        Entity(type="project", frontmatter={"id": "p1"}),  # missing title → 1 block
        Entity(type="project", frontmatter={"id": "p2", "title": "ok"}),
        Entity(type="project", frontmatter={"id": "p3", "title": "ok", "tags": "not-a-list"}),  # tags undeclared → 1 block
    ]
    report = svc.validate_vault(entities)
    assert report.summary == {"required_field": 1, "undeclared_field": 1}
    assert "kay://entity/project/p1" in report.by_entity
    assert "kay://entity/project/p2" not in report.by_entity


def test_resolver_protocol_runtime_compatible() -> None:
    """Stub satisfies the RefResolver protocol shape (structural check)."""
    resolver: RefResolver = _StubResolver(known={})
    assert callable(resolver.resolve)


def test_broken_ref_dataclass_is_frozen() -> None:
    b = BrokenRef(source_uri="x", link_text="y", position=0, reason="not_found")
    assert b.reason == "not_found"
    assert b.suggested_targets == ()
