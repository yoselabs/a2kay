"""A link field value is readable as a link and points at a kind its field accepts
(ADR 0038, links-as-values D5). A bare name or ``type/id`` is input, not an error."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec
from a2kay.services.validation import Entity, ValidationResult, ValidationService

if TYPE_CHECKING:
    from collections.abc import Collection

_STATEMENT_FIELDS = (
    FieldSpec(name="content", required=True),
    FieldSpec(name="evidence", type="list[link[any]]"),
    FieldSpec(name="attributed_to", type="link[person]"),
)
_PERSON = EntityType(
    name="person",
    file_pattern="People/{slug}/README.md",
    shape="container",
    fields=(
        FieldSpec(name="title"),
        FieldSpec(name="employer", type="list[link[company]]"),
        FieldSpec(name="statements", type="list[statement]", fields=_STATEMENT_FIELDS, item_key="content"),
    ),
)
_KINDS = {name: EntityType(name=name, file_pattern=f"{name}/{{slug}}.md", shape="leaf") for name in ("company", "call", "artifact")}

# What exists: an Acme company, an intro call, Sam Okoro and person 12.
_KNOWN = {
    "acme": "kay://entity/company/acme",
    "intro-call": "kay://entity/call/intro-call",
    "sam-okoro": "kay://entity/person/sam-okoro",
    "acme-contract": "kay://entity/artifact/acme-contract",
    "person/12": "kay://entity/person/12",
}


class _Resolver:
    def resolve(
        self, link_text: str, source_type: str, *, kinds: Collection[str] | None = None
    ) -> tuple[str | None, list[tuple[str, float]]]:
        del source_type
        uri = _KNOWN.get(link_text)
        if uri is not None and kinds is not None and uri.split("/")[3] not in kinds:
            uri = None
        return uri, []


def _validate(frontmatter: dict[str, object]) -> ValidationResult:
    svc = ValidationService(schemas={"person": _PERSON, **_KINDS}, ref_resolver=_Resolver())
    return svc.validate_entity(Entity(type="person", fields={"title": "Robin Vale", **frontmatter}, body=""))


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


def test_a_bare_name_is_accepted() -> None:
    assert _validate({"employer": ["acme"]}).errors == ()


def test_a_bare_name_inside_an_inline_item_is_accepted() -> None:
    result = _validate({"statements": [{"content": "Robin works at Acme", "evidence": ["Acme contract"]}]})
    assert _errors(result, "link_format") == []


def test_a_type_id_is_accepted() -> None:
    assert _validate({"employer": ["company/acme"]}).errors == ()


def test_an_empty_or_malformed_value_is_refused() -> None:
    result = _validate({"employer": ["", "[[Acme"]})
    assert result.severity == "block"
    assert len(_errors(result, "link_format")) == 2


def test_a_mapping_with_neither_ref_nor_title_is_refused() -> None:
    result = _validate({"employer": [{"ref": None, "title": ""}]})
    assert _errors(result, "link_format")


def test_a_read_mapping_is_accepted() -> None:
    assert _validate({"employer": [{"ref": "company/acme", "title": "Acme"}]}).errors == ()


def test_a_name_matching_only_another_kind_is_refused() -> None:
    result = _validate({"employer": ["intro-call"]})
    reasons = _errors(result, "link_target")
    assert any("company" in r and "call" in r for r in reasons), reasons


def test_an_anchor_at_the_wrong_kind_is_refused() -> None:
    result = _validate({"employer": ["person/12"]})
    reasons = _errors(result, "link_target")
    assert any("company" in r and "person" in r for r in reasons), reasons


def test_an_anchor_is_judged_even_when_nothing_resolves_it() -> None:
    # A file's explicit anchor names its kind: `validate_vault` judges it without the graph.
    svc = ValidationService(schemas={"person": _PERSON, **_KINDS})
    result = svc.validate_entity(Entity(type="person", fields={"title": "Robin Vale", "employer": ["[[call/9|Intro]]"]}, body=""))
    assert [e.check for e in result.errors] == ["link_target"]


def test_an_inline_link_to_the_wrong_kind_is_refused() -> None:
    result = _validate({"statements": [{"content": "x", "attributed_to": "[[acme]]"}]})
    assert _errors(result, "link_target")


def test_a_link_to_a_missing_entity_is_allowed() -> None:
    assert _validate({"employer": ["Fabrikam"]}).errors == ()
    assert _validate({"employer": ["[[future-co]]"]}).errors == ()


def test_any_accepts_every_kind() -> None:
    result = _validate({"statements": [{"content": "x", "evidence": ["[[intro-call]]", "[[acme]]"]}]})
    assert result.errors == ()
