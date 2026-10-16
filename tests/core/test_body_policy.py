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

from typing import Any

import pytest

from a2kay.core.schema import EntityType, IdSpec, ProjectionSpec
from a2kay.services.validation import Entity, ValidationService


def _type(name: str = "t", **kw: object) -> EntityType:
    return EntityType(id=IdSpec(type="given"), name=name, file_pattern=f"{name.title()}s/{{slug}}.md", shape="leaf", **kw)  # type: ignore[arg-type]


def _findings(schema: EntityType, body: str) -> list[str]:
    svc = ValidationService(schemas={schema.name: schema})
    result = svc.validate_entity(Entity(type=schema.name, fields={"title": "X"}, body=body))
    return [f.check for f in (*result.warnings, *result.errors)]


# --- what the type declares ---------------------------------------------------


@pytest.mark.parametrize(
    ("kw", "policy"),
    [
        pytest.param({}, "optional", id="an-undeclared-type-is-optional"),
        pytest.param({"projection": ProjectionSpec()}, "derived", id="a-projected-type-is-derived-without-saying-so"),
    ],
)
def test_a_type_that_declares_no_policy_reads_one(kw: dict[str, Any], policy: str) -> None:
    assert _type(**kw).body_policy == policy


def test_declaring_a_body_policy_alongside_a_projection_is_refused() -> None:
    with pytest.raises(ValueError, match="projection"):
        _type(projection=ProjectionSpec(), body="expected")


def test_a_declared_policy_is_what_it_says() -> None:
    assert _type(body="none").body_policy == "none"
    assert _type(body="expected").body_policy == "expected"


# --- what validation makes of it ----------------------------------------------


@pytest.mark.parametrize(
    ("policy", "body"),
    [
        pytest.param("none", "Some prose.", id="a-body-on-a-type-that-declares-none"),
        pytest.param("expected", "", id="an-empty-body-on-a-type-that-expects-one"),
        # Whitespace counts as empty.
        pytest.param("expected", "", id="whitespace-counts-as-empty-nothing"),
        pytest.param("expected", "\n", id="whitespace-counts-as-empty-newline"),
        pytest.param("expected", "   \n\t\n  ", id="whitespace-counts-as-empty-mixed"),
    ],
)
def test_a_body_that_breaks_the_policy_is_a_finding(policy: str, body: str) -> None:
    assert "body_policy" in _findings(_type(body=policy), body)


@pytest.mark.parametrize(
    ("kw", "body"),
    [
        pytest.param({"body": "none"}, "", id="no-body-on-a-type-that-declares-none"),
        pytest.param({"body": "expected"}, "Real content.", id="a-real-body-on-a-type-that-expects-one"),
        pytest.param({}, "", id="an-optional-type-asserts-nothing-without-a-body"),
        pytest.param({}, "Some prose.", id="an-optional-type-asserts-nothing-with-a-body"),
        # The converter writes a projected type's body; its content is not the author's to answer for.
        pytest.param({"projection": ProjectionSpec()}, "", id="a-projected-type-asserts-nothing-without-a-body"),
        pytest.param({"projection": ProjectionSpec()}, "Converted content.", id="a-projected-type-asserts-nothing-with-a-body"),
    ],
)
def test_a_body_that_keeps_the_policy_is_clean(kw: dict[str, Any], body: str) -> None:
    assert "body_policy" not in _findings(_type(**kw), body)


def test_the_finding_is_warn_by_default() -> None:
    svc = ValidationService(schemas={"t": _type(body="none")})
    result = svc.validate_entity(Entity(type="t", fields={"title": "X"}, body="Some prose."))
    assert result.severity == "warn"
    assert [f.check for f in result.warnings] == ["body_policy"]


def test_a_type_can_escalate_the_check_to_block() -> None:
    schema = _type(body="none", validation_overrides={"body_policy": "block"})
    svc = ValidationService(schemas={"t": schema})
    result = svc.validate_entity(Entity(type="t", fields={"title": "X"}, body="Some prose."))
    assert result.severity == "block"
    assert [f.check for f in result.errors] == ["body_policy"]


def test_the_reason_names_the_policy_so_a_report_is_actionable() -> None:
    svc = ValidationService(schemas={"t": _type(body="none")})
    (finding,) = svc.validate_entity(Entity(type="t", fields={"title": "X"}, body="Some prose.")).warnings
    assert "none" in finding.reason
