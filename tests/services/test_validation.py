from __future__ import annotations

import ast
from pathlib import Path
from typing import cast, get_args

import a2kay
from a2kay.core.schema import CheckName, EntityType, FieldSpec, IdSpec, Severity
from a2kay.services.validation import (
    DEFAULT_SEVERITY,
    BrokenRef,
    Entity,
    Finding,
    RefResolver,
    ValidationService,
    basis_findings,
)
from tests.conftest import build_vault


def _project_schema(**overrides: Severity) -> EntityType:
    return EntityType(
        id=IdSpec(type="given"),
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        shape="container",
        fields=(FieldSpec(name="title", type="string", required=True),),
        validation_overrides=cast("dict[CheckName, Severity]", overrides),
    )


# A kind placed inside its parent's folder, so `project → timeline` is a child relation.
_TIMELINE = EntityType(
    id=IdSpec(type="given"), name="timeline", file_pattern="{parent_path}/timeline.md", shape="leaf", parents=("project",)
)


def test_validate_entity_ok_when_all_required_present() -> None:
    svc = ValidationService(schemas={"project": _project_schema()})
    res = svc.validate_entity(
        Entity(type="project", id="p1", fields={"title": "x"}),
    )
    assert res.is_ok
    assert res.severity is None


def test_missing_required_field_blocks_by_default() -> None:
    """A kind that declares a field required means it (R186#C4, flipped 2026-08-31)."""
    svc = ValidationService(schemas={"project": _project_schema()})
    res = svc.validate_entity(Entity(type="project", id="p1", body=""))
    assert res.severity == "block"
    assert Finding(check="required_field", reason="missing:title") in res.errors
    assert res.warnings == ()


def test_per_type_override_relaxes_required_field_to_warn() -> None:
    """A kind can still opt out — scratch kinds should not be unwritable."""
    svc = ValidationService(schemas={"project": _project_schema(required_field="warn")})
    res = svc.validate_entity(Entity(type="project", id="p1", body=""))
    assert res.severity == "warn"
    assert any(w.check == "required_field" for w in res.warnings)
    assert res.errors == ()


def test_a_child_relation_is_not_a_frontmatter_check() -> None:
    """A child is a file the entity contains (ADR 0027), which validate_vault checks."""
    svc = ValidationService(schemas={"project": _project_schema(), "timeline": _TIMELINE})
    res = svc.validate_entity(Entity(type="project", id="p1", fields={"title": "x"}, body=""))
    assert not any(w.check == "required_relation" for w in res.warnings)


def test_unknown_type_is_schema_drift_warn_not_block() -> None:
    svc = ValidationService()
    res = svc.validate_entity(Entity(type="super_secret", id="x", body=""))
    assert res.severity == "warn"
    assert any(w.check == "schema_drift" and "unknown_type" in w.reason for w in res.warnings)


class _StubResolver:
    def __init__(self, known: dict[str, str], candidates: dict[str, list[tuple[str, float]]] | None = None) -> None:
        self.known = known
        self.candidates = candidates or {}

    def resolve(
        self, link_text: str, source_type: str, *, kinds: object = None, scope: str | None = None
    ) -> tuple[str | None, list[tuple[str, float]]]:
        del source_type, kinds, scope
        if link_text in self.known:
            return self.known[link_text], []
        return None, self.candidates.get(link_text, [])


def test_validate_refs_returns_empty_when_all_resolved() -> None:
    resolver = _StubResolver(known={"globex": "kay://entity/org/globex"})
    svc = ValidationService(ref_resolver=resolver)
    entity = Entity(id="n1", type="note", body="see [[globex]] today")
    assert svc.validate_refs(entity) == []


def test_validate_refs_flags_unresolved_with_suggestions() -> None:
    resolver = _StubResolver(
        known={},
        candidates={"Globex": [("kay://entity/org/globex", 0.9)]},
    )
    svc = ValidationService(ref_resolver=resolver)
    entity = Entity(id="n1", type="note", body="hi [[Globex]] x")
    broken = svc.validate_refs(entity)
    assert len(broken) == 1
    assert broken[0].link_text == "Globex"
    assert broken[0].reason == "not_found"
    assert broken[0].suggested_targets == ("kay://entity/org/globex",)


def test_validate_refs_ambiguous_stays_pending() -> None:
    """Spec: multi-candidate matches MUST NOT auto-resolve — left in suggested_targets."""
    resolver = _StubResolver(
        known={},
        candidates={
            "globex": [
                ("kay://entity/org/globex", 0.8),
                ("kay://entity/tool/globex-cli", 0.7),
            ],
        },
    )
    svc = ValidationService(ref_resolver=resolver)
    entity = Entity(id="n1", type="note", body="[[globex]]")
    broken = svc.validate_refs(entity)
    assert len(broken) == 1
    assert set(broken[0].suggested_targets) == {
        "kay://entity/org/globex",
        "kay://entity/tool/globex-cli",
    }


def test_validate_vault_aggregates_summary() -> None:
    svc = ValidationService(schemas={"project": _project_schema(), "timeline": _TIMELINE})
    entities = [
        Entity(type="project", id="p1"),  # missing title → 1 block
        Entity(type="project", id="p2", fields={"title": "ok"}),
        Entity(type="project", id="p3", fields={"title": "ok", "tags": "not-a-list"}),  # tags undeclared → 1 block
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


def _source_files() -> list[Path]:
    return sorted(Path(a2kay.__file__).parent.rglob("*.py"))


def _produced_check_codes() -> set[str]:
    """Every check code the source produces: a ``Finding("x", ...)`` first argument or a ``check="x"`` keyword."""
    produced: set[str] = set()
    for path in _source_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            if name == "Finding" and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                produced.add(node.args[0].value)
            produced.update(
                kw.value.value
                for kw in node.keywords
                if kw.arg == "check" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str)
            )
    return produced


# Codes made as the prefix of a message string, where no call names them (``"unbound_link: ..."``).
_PREFIXED = ("unbound_link", "novelty_unchecked")


def test_every_produced_check_code_is_declared_with_a_severity() -> None:
    declared = set(get_args(CheckName))
    source = "\n".join(p.read_text(encoding="utf-8") for p in _source_files())

    assert all(f"{code}: " in source for code in _PREFIXED)
    assert (_produced_check_codes() | set(_PREFIXED)) - declared == set()
    assert declared == set(DEFAULT_SEVERITY)


# --- the anchor matrix: what a claim kind needs to stand on (ADR 0062, 0065) ----------------------------------

_ANCHORS = ("evidence", "derived_from", "source_lost", "blocks", "positions")
_ANCHORS_OF = {
    "observation": {"derived_from", "source_lost"},
    "decision": {"derived_from", "source_lost"},
    "question": {"derived_from", "source_lost", "blocks", "positions"},
    "assessment": {"evidence", "derived_from", "source_lost"},
    "option": {"evidence", "derived_from", "source_lost"},
}


def _stands(kind: str, held: frozenset[str]) -> bool:
    """Which combinations of anchor fields a write is accepted with, written out per kind.

    Never both of ``derived_from`` and ``source_lost``, on any kind; then at least one of the kind's anchors:
    an observation and a decision, a record or its loss; an assessment and an option, also their evidence;
    a question, also what it blocks or the positions it weighs (a2kay-ba8o.31)."""
    return not {"derived_from", "source_lost"} <= held and bool(_ANCHORS_OF[kind] & held)


def test_every_claim_kind_accepts_and_refuses_the_anchor_combinations_it_always_did(tmp_path: Path) -> None:
    store = build_vault(tmp_path).ontology
    wrong = [
        (kind, sorted(held))
        for kind in _ANCHORS_OF
        for mask in range(2 ** len(_ANCHORS))
        if (held := frozenset(a for i, a in enumerate(_ANCHORS) if mask >> i & 1))
        and (not basis_findings(store.get(kind), {name: ["x"] for name in held})) != _stands(kind, held)
    ]
    assert wrong == []


def test_the_empty_combination_is_refused_on_every_claim_kind(tmp_path: Path) -> None:
    store = build_vault(tmp_path).ontology
    assert all(basis_findings(store.get(kind), {}) for kind in _ANCHORS_OF)


def test_a_string_past_its_max_length_is_refused_naming_the_limit() -> None:
    schema = EntityType.model_validate(
        {
            "name": "widget",
            "file_pattern": "Widgets/{slug}.md",
            "id": {"type": "slug"},
            "shape": "leaf",
            "when_to_use": "A widget.",
            "fields": [{"name": "summary", "type": "string", "max_length": 10}],
        }
    )
    svc = ValidationService(schemas={"widget": schema})
    fits = svc.validate_entity(Entity(type="widget", fields={"summary": "x" * 10}, body=""))
    assert [e.check for e in fits.errors] == []
    over = svc.validate_entity(Entity(type="widget", fields={"summary": "x" * 11}, body=""))
    assert [e.check for e in over.errors] == ["too_long"]
    assert "10" in over.errors[0].reason


def test_a_set_member_outside_the_fields_enum_is_refused_with_the_allowed_values() -> None:
    schema = EntityType.model_validate(
        {
            "name": "widget",
            "file_pattern": "Widgets/{slug}.md",
            "id": {"type": "slug"},
            "shape": "leaf",
            "when_to_use": "A widget.",
            "fields": [{"name": "needs", "type": "set[string]", "enum": ["code", "files"]}],
        }
    )
    svc = ValidationService(schemas={"widget": schema})
    assert [e.check for e in svc.validate_entity(Entity(type="widget", fields={"needs": ["code"]}, body="")).errors] == []
    bad = svc.validate_entity(Entity(type="widget", fields={"needs": ["code", "telepathy"]}, body=""))
    assert [e.check for e in bad.errors] == ["invalid_value"]
    assert "code, files" in bad.errors[0].reason
