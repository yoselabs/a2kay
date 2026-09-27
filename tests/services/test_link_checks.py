"""Links are written `[[target]]` and point at a kind their field accepts (ADR 0038)."""

from __future__ import annotations

from a2kay.core.schema import EntityType, FieldSpec
from a2kay.services.validation import Entity, ValidationResult, ValidationService

_STATEMENT_FIELDS = (
    FieldSpec(name="content", required=True),
    FieldSpec(name="evidence", type="list[link[any]]"),
    FieldSpec(name="attributed_to", type="link[person]"),
)
_PERSON = EntityType(
    name="person",
    file_pattern="People/{slug}/README.md",
    fields=(
        FieldSpec(name="title"),
        FieldSpec(name="employer", type="list[link[company]]"),
        FieldSpec(name="statements", type="list[statement]", fields=_STATEMENT_FIELDS, item_key="content"),
    ),
)

# What exists: an Acme company, an intro call, and Sam Okoro.
_KNOWN = {
    "acme": "kay://entity/company/acme",
    "intro-call": "kay://entity/call/intro-call",
    "sam-okoro": "kay://entity/person/sam-okoro",
    "acme-contract": "kay://entity/artifact/acme-contract",
}


class _Resolver:
    def resolve(self, link_text: str, source_type: str) -> tuple[str | None, list[tuple[str, float]]]:
        del source_type
        return _KNOWN.get(link_text), []


def _validate(frontmatter: dict[str, object]) -> ValidationResult:
    svc = ValidationService(schemas={"person": _PERSON}, ref_resolver=_Resolver())
    return svc.validate_entity(Entity(type="person", frontmatter={"title": "Robin Vale", **frontmatter}, body=""))


def _errors(result: ValidationResult, check: str) -> list[str]:
    return [e.reason for e in result.errors if e.check == check]


def test_wikilinks_to_the_right_kinds_are_clean() -> None:
    result = _validate(
        {
            "employer": ["[[acme]]"],
            "statements": [{"content": "Robin works at Acme", "evidence": ["[[acme-contract]]"], "attributed_to": "[[sam-okoro]]"}],
        },
    )
    assert result.errors == ()


def test_a_bare_link_is_refused() -> None:
    result = _validate({"employer": ["acme"]})
    assert result.severity == "block"
    assert any("[[acme]]" in r for r in _errors(result, "link_format"))


def test_a_bare_link_inside_an_inline_item_is_refused() -> None:
    result = _validate({"statements": [{"content": "Robin works at Acme", "evidence": ["acme-contract"]}]})
    reasons = _errors(result, "link_format")
    assert any("statements" in r and "[[acme-contract]]" in r for r in reasons), reasons


def test_a_link_to_the_wrong_kind_is_refused() -> None:
    result = _validate({"employer": ["[[intro-call]]"]})
    reasons = _errors(result, "link_target")
    assert any("company" in r and "call" in r for r in reasons), reasons


def test_an_inline_link_to_the_wrong_kind_is_refused() -> None:
    result = _validate({"statements": [{"content": "x", "attributed_to": "[[acme]]"}]})
    assert _errors(result, "link_target")


def test_a_link_to_a_missing_entity_is_allowed() -> None:
    result = _validate({"employer": ["[[future-co]]"]})
    assert result.errors == ()


def test_any_accepts_every_kind() -> None:
    result = _validate({"statements": [{"content": "x", "evidence": ["[[intro-call]]", "[[acme]]"]}]})
    assert result.errors == ()
