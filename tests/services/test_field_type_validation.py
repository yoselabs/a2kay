"""Field-value validation wired into validate_entity (Change 2, group 4)."""

from __future__ import annotations

import datetime

from a2kay.core import frontmatter_io
from a2kay.core.schema import EntityType, FieldSpec
from a2kay.services.validation import Entity, ValidationService
from tests._helpers import statements_field


def _svc() -> ValidationService:
    schema = EntityType(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        fields=(
            FieldSpec(name="title", type="string", required=True),
            FieldSpec(name="created", type="datetime"),
            FieldSpec(name="tags", type="list[string]"),
            FieldSpec(name="status", type="string", enum=("active", "parked", "done")),
        ),
    )
    return ValidationService(schemas={"project": schema})


def _checks(result) -> list[str]:
    return [w.check for w in result.warnings] + [e.check for e in result.errors]


def _reasons(result, check: str) -> list[str]:
    return [w.reason for w in result.warnings if w.check == check] + [e.reason for e in result.errors if e.check == check]


def test_wrong_datetime_warns_type_coerce() -> None:
    r = _svc().validate_entity(Entity(type="project", frontmatter={"title": "X", "created": "banana"}, body=""))
    assert r.severity == "warn"
    assert "type_coerce" in _checks(r)
    assert any("created" in reason for reason in _reasons(r, "type_coerce"))


def test_scalar_for_list_field_warns() -> None:
    r = _svc().validate_entity(Entity(type="project", frontmatter={"title": "X", "tags": "notalist"}, body=""))
    assert "type_coerce" in _checks(r)
    assert any("tags" in reason for reason in _reasons(r, "type_coerce"))


def test_enum_violation_warns() -> None:
    r = _svc().validate_entity(Entity(type="project", frontmatter={"title": "X", "status": "bogus"}, body=""))
    assert "type_coerce" in _checks(r)
    assert any("status" in reason for reason in _reasons(r, "type_coerce"))


def test_valid_frontmatter_passes() -> None:
    r = _svc().validate_entity(
        Entity(type="project", frontmatter={"title": "X", "created": "2026-04-27T10:00:00Z", "tags": ["a", "b"], "status": "active"}),
    )
    assert r.severity is None
    assert "type_coerce" not in _checks(r)


def test_bare_date_object_is_normalized_not_flagged() -> None:
    # ruamel parses `created: 2026-04-27` into a datetime.date; on disk it is a
    # string, so it must not be flagged as a type error (Change 2 task 6.1/6.2).
    r = _svc().validate_entity(Entity(type="project", frontmatter={"title": "X", "created": datetime.date(2026, 4, 27)}, body=""))
    assert "type_coerce" not in _checks(r)


def test_numeric_id_is_not_flagged() -> None:
    # Real KB writes `id: 136` as a bare YAML int; id is a string identity
    # everywhere in the system, so it must not warn (Change 2 task 6.2 finding).
    svc = ValidationService(
        schemas={
            "project": EntityType(
                name="project",
                file_pattern="Projects/{id}-{slug}/README.md",
                fields=(FieldSpec(name="id", type="string", required=True), FieldSpec(name="title", type="string", required=True)),
            ),
        },
    )
    r = svc.validate_entity(Entity(type="project", frontmatter={"id": 136, "title": "a2kay"}, body=""))
    assert "type_coerce" not in _checks(r)


def test_missing_required_field_still_warns_required_field_only() -> None:
    # Presence stays owned by required_field; the type pass must not double-report.
    r = _svc().validate_entity(Entity(type="project", frontmatter={"created": "2026-04-27"}, body=""))
    assert "required_field" in _checks(r)
    assert _reasons(r, "required_field") == ["missing:title"]
    # No spurious type_coerce for the absent field.
    assert "type_coerce" not in _checks(r)


# --- nested objects (nested-field-validation) ---------------------------------


def _svc_statements() -> ValidationService:
    schema = EntityType(
        name="company",
        file_pattern="Companies/{id}-{slug}/README.md",
        fields=(
            FieldSpec(
                name="statements",
                type="list[object]",
                fields=(
                    FieldSpec(name="content", type="string", required=True),
                    FieldSpec(name="link", type="string"),
                    FieldSpec(name="evidence", type="list[string]"),
                ),
            ),
        ),
    )
    return ValidationService(schemas={"company": schema})


def test_nested_missing_required_subfield_warns_type_coerce() -> None:
    r = _svc_statements().validate_entity(Entity(type="company", frontmatter={"statements": [{"link": "[[x]]"}]}, body=""))
    assert r.severity == "warn"
    assert "type_coerce" in _checks(r)
    assert any("statements" in reason for reason in _reasons(r, "type_coerce"))


def test_nested_wellformed_value_is_clean() -> None:
    fm = {"statements": [{"content": "Robin's employer", "link": "[[Robin]]", "evidence": ["[[scan]]"]}]}
    r = _svc_statements().validate_entity(Entity(type="company", frontmatter=fm, body=""))
    assert r.severity is None


def _svc_nested_date() -> ValidationService:
    """A ``datetime`` sub-field inside an ``object`` — where the normalizer stopped."""
    schema = EntityType(
        name="company",
        file_pattern="Companies/{id}-{slug}/README.md",
        fields=(
            FieldSpec(
                name="founding",
                type="object",
                fields=(FieldSpec(name="on", type="datetime"), FieldSpec(name="where", type="string")),
            ),
            FieldSpec(
                name="rounds",
                type="list[object]",
                fields=(FieldSpec(name="closed", type="datetime"),),
            ),
        ),
    )
    return ValidationService(schemas={"company": schema})


def test_a_date_inside_an_object_field_is_normalized_not_flagged() -> None:
    # ruamel parses `on: 2026-04-27` into a datetime.date wherever it appears, but
    # _normalize_for_jsonschema recursed into `list` and not into `dict` — so a date
    # one level down reached jsonschema as a raw date and false-failed `type: string`.
    fm = {"founding": {"on": datetime.date(2026, 4, 27), "where": "Almaty"}}
    r = _svc_nested_date().validate_entity(Entity(type="company", frontmatter=fm, body=""))
    assert "type_coerce" not in _checks(r), _reasons(r, "type_coerce")


def test_a_date_inside_a_list_of_objects_is_normalized_not_flagged() -> None:
    fm = {"rounds": [{"closed": datetime.date(2026, 4, 27)}, {"closed": datetime.datetime(2026, 5, 1, 9, 30, tzinfo=datetime.UTC)}]}
    r = _svc_nested_date().validate_entity(Entity(type="company", frontmatter=fm, body=""))
    assert "type_coerce" not in _checks(r), _reasons(r, "type_coerce")


def test_every_spelling_ruamel_produces_survives_a_real_round_trip() -> None:
    """The four Python types a ``datetime`` sub-field can actually arrive as.

    Parsed by the project's own loader, not hand-built, because which type ruamel
    hands back depends on how the author spelled the value: a bare date is a
    ``datetime.date``, a timestamp is ruamel's ``TimeStamp``, and a quoted one is a
    ``DoubleQuotedScalarString``. All of them appear in a real vault.
    """
    doc = frontmatter_io.parse(
        "---\n"
        "founding:\n"
        "  on: 2026-04-27\n"
        "  where: Almaty\n"
        "rounds:\n"
        "  - closed: 2026-05-01T09:30:00Z\n"
        '  - closed: "2026-06-01"\n'
        "---\n"
        "body\n"
    )
    r = _svc_nested_date().validate_entity(Entity(type="company", frontmatter=doc.frontmatter, body=doc.body))
    assert "type_coerce" not in _checks(r), _reasons(r, "type_coerce")


def test_a_date_two_levels_down_is_normalized() -> None:
    """The recursion has to be general, not one extra level of special case."""
    fm = {"rounds": [{"closed": [datetime.date(2026, 4, 27)]}]}
    r = _svc_nested_date().validate_entity(Entity(type="company", frontmatter=fm, body=""))
    # `closed` is declared a datetime, not a list, so the LIST is the violation —
    # but never the date inside it.
    assert not any("date(" in reason or "datetime.date" in reason for reason in _reasons(r, "type_coerce"))


# --- statements, the core inline kind (ADR 0038) --------------------------------


def _svc_supports_statements() -> ValidationService:
    schema = EntityType(name="company", file_pattern="Companies/{id}-{slug}/README.md", fields=(statements_field(),))
    return ValidationService(schemas={"company": schema})


def test_statements_wellformed_is_clean() -> None:
    fm = {"statements": [{"content": "Fabrikam is a Acme client", "link": "[[fabrikam]]", "evidence": ["[[scan]]"]}]}
    assert _svc_supports_statements().validate_entity(Entity(type="company", frontmatter=fm, body="")).severity is None


def test_statements_missing_content_warns() -> None:
    r = _svc_supports_statements().validate_entity(Entity(type="company", frontmatter={"statements": [{"link": "[[x]]"}]}, body=""))
    assert r.severity == "warn"
    assert "type_coerce" in _checks(r)


def test_no_statements_is_clean() -> None:
    assert _svc_supports_statements().validate_entity(Entity(type="company", frontmatter={"title": "X"}, body="")).severity is None


def test_statements_attributed_to_validates_alongside_evidence() -> None:
    fm = {
        "statements": [
            {
                "content": "FastMCP 3.x ships typed errors",
                "attributed_to": "[[person/12|Alex]]",
                "evidence": ["[[artifact/7|call-transcript]]"],
            },
        ],
    }
    assert _svc_supports_statements().validate_entity(Entity(type="company", frontmatter=fm, body="")).severity is None
