"""What a type says its body is for, and what happens when a file disagrees.

a2kay is a database whose rows are markdown files: frontmatter is the typed row,
the body is a text column. Until now no type could say whether that column meant
anything for it, so nothing could be checked and templates could not be held to
it — the live vault carries 231 byte-identical `# Timeline\\n\\n## \\n\\n- Created.`
bodies because nothing ever said a timeline was supposed to have real content.

Four modes, one of which cannot be written down: a type carrying a `projection`
has a machine-written body by definition, so `derived` is read off the projection
rather than declared twice.
"""

from __future__ import annotations

import pytest

from a2kay.core.schema import EntityType, ProjectionSpec
from a2kay.services.validation import Entity, ValidationService


def _type(name: str = "t", **kw: object) -> EntityType:
    return EntityType(name=name, file_pattern=f"{name.title()}s/{{slug}}.md", **kw)  # type: ignore[arg-type]


def _findings(schema: EntityType, body: str) -> list[str]:
    svc = ValidationService(schemas={schema.name: schema})
    result = svc.validate_entity(Entity(type=schema.name, frontmatter={"title": "X"}, body=body))
    return [f.check for f in (*result.warnings, *result.errors)]


# --- what the type declares ---------------------------------------------------


def test_an_undeclared_type_is_optional() -> None:
    assert _type().body_policy == "optional"


def test_a_projected_type_is_derived_without_saying_so() -> None:
    assert _type(projection=ProjectionSpec()).body_policy == "derived"


def test_declaring_a_body_policy_alongside_a_projection_is_refused() -> None:
    with pytest.raises(ValueError, match="projection"):
        _type(projection=ProjectionSpec(), body="expected")


def test_a_declared_policy_is_what_it_says() -> None:
    assert _type(body="none").body_policy == "none"
    assert _type(body="expected").body_policy == "expected"


# --- what validation makes of it ----------------------------------------------


def test_a_body_on_a_type_that_declares_none_is_a_finding() -> None:
    assert "body_policy" in _findings(_type(body="none"), "Some prose.")


def test_no_body_on_a_type_that_declares_none_is_clean() -> None:
    assert "body_policy" not in _findings(_type(body="none"), "")


def test_an_empty_body_on_a_type_that_expects_one_is_a_finding() -> None:
    assert "body_policy" in _findings(_type(body="expected"), "")


@pytest.mark.parametrize("body", ["", "\n", "   \n\t\n  "])
def test_whitespace_counts_as_empty(body: str) -> None:
    assert "body_policy" in _findings(_type(body="expected"), body)


def test_a_real_body_on_a_type_that_expects_one_is_clean() -> None:
    assert "body_policy" not in _findings(_type(body="expected"), "Real content.")


@pytest.mark.parametrize("body", ["", "Some prose."])
def test_an_optional_type_asserts_nothing_either_way(body: str) -> None:
    assert "body_policy" not in _findings(_type(), body)


@pytest.mark.parametrize("body", ["", "Converted content."])
def test_a_projected_type_asserts_nothing_either_way(body: str) -> None:
    # The converter writes that body; its content is not the author's to answer for.
    assert "body_policy" not in _findings(_type(projection=ProjectionSpec()), body)


def test_the_finding_is_warn_by_default() -> None:
    svc = ValidationService(schemas={"t": _type(body="none")})
    result = svc.validate_entity(Entity(type="t", frontmatter={"title": "X"}, body="Some prose."))
    assert result.severity == "warn"
    assert [f.check for f in result.warnings] == ["body_policy"]


def test_a_type_can_escalate_the_check_to_block() -> None:
    schema = _type(body="none", validation_overrides={"body_policy": "block"})
    svc = ValidationService(schemas={"t": schema})
    result = svc.validate_entity(Entity(type="t", frontmatter={"title": "X"}, body="Some prose."))
    assert result.severity == "block"
    assert [f.check for f in result.errors] == ["body_policy"]


def test_the_reason_names_the_policy_so_a_report_is_actionable() -> None:
    svc = ValidationService(schemas={"t": _type(body="none")})
    (finding,) = svc.validate_entity(Entity(type="t", frontmatter={"title": "X"}, body="Some prose.")).warnings
    assert "none" in finding.reason
