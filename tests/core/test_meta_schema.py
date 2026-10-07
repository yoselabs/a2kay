"""Meta-schema validates type definitions (Change 2, group 3)."""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

from a2kay.core.meta_schema import validate_type_definition

_PACKS = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "packs"
_YAML = YAML(typ="safe")


def test_unknown_type_token_rejected() -> None:
    reasons = validate_type_definition(
        {"name": "bad", "file_pattern": "Bad/{slug}.md", "shape": "leaf", "fields": [{"name": "x", "type": "flurb"}]},
    )
    assert reasons
    assert any("flurb" in r or "type" in r.lower() for r in reasons)


def test_non_array_enum_rejected() -> None:
    reasons = validate_type_definition(
        {"name": "bad", "file_pattern": "Bad/{slug}.md", "shape": "leaf", "fields": [{"name": "x", "enum": "active"}]},
    )
    assert reasons


def test_empty_enum_rejected() -> None:
    reasons = validate_type_definition(
        {"name": "bad", "file_pattern": "Bad/{slug}.md", "shape": "leaf", "fields": [{"name": "x", "enum": []}]},
    )
    assert reasons


def test_well_formed_projection_accepted() -> None:
    """attachment-projection D-1: a well-formed ``projection`` object validates."""
    reasons = validate_type_definition(
        {
            "name": "artifact",
            "file_pattern": "Artifacts/{slug}.md",
            "shape": "leaf",
            "when_to_use": "A produced deliverable.",
            "projection": {"source_role": "source"},
        },
    )
    assert reasons == []


def test_empty_projection_object_accepted() -> None:
    """``source_role`` defaults, so a bare ``projection: {}`` is well-formed."""
    reasons = validate_type_definition(
        {
            "name": "artifact",
            "file_pattern": "Artifacts/{slug}.md",
            "shape": "leaf",
            "when_to_use": "A produced deliverable.",
            "projection": {},
        },
    )
    assert reasons == []


def test_malformed_projection_rejected() -> None:
    """A ``projection`` that is not a well-formed object fails meta-schema validation."""
    reasons = validate_type_definition(
        {
            "name": "artifact",
            "file_pattern": "Artifacts/{slug}.md",
            "shape": "leaf",
            "when_to_use": "A produced deliverable.",
            "projection": "source",
        },
    )
    assert reasons
    assert any("projection" in r for r in reasons)


def test_projection_bad_source_role_rejected() -> None:
    """A non-string ``source_role`` is rejected."""
    reasons = validate_type_definition(
        {
            "name": "artifact",
            "file_pattern": "Artifacts/{slug}.md",
            "shape": "leaf",
            "when_to_use": "A produced deliverable.",
            "projection": {"source_role": 5},
        },
    )
    assert reasons
    assert any("projection" in r or "source_role" in r for r in reasons)


def test_bad_cardinality_token_rejected() -> None:
    reasons = validate_type_definition(
        {
            "name": "bad",
            "file_pattern": "Bad/{slug}.md",
            "shape": "leaf",
            "children": {"project": "many"},
        },
    )
    assert reasons


def test_well_formed_type_passes() -> None:
    reasons = validate_type_definition(
        {
            "name": "widget",
            "file_pattern": "Widgets/{slug}.md",
            "shape": "leaf",
            "when_to_use": "Reach for a widget when you need a widget.",
            "fields": [{"name": "status", "type": "string", "enum": ["a", "b"]}],
        },
    )
    assert reasons == []


def test_missing_when_to_use_rejected() -> None:
    """lean-ontology D-4: every type MUST declare a non-empty `when_to_use`."""
    reasons = validate_type_definition({"name": "bad", "file_pattern": "Bad/{slug}.md", "shape": "leaf"})
    assert reasons
    assert any("when_to_use" in r for r in reasons)


def test_empty_when_to_use_rejected() -> None:
    reasons = validate_type_definition({"name": "bad", "file_pattern": "Bad/{slug}.md", "shape": "leaf", "when_to_use": ""})
    assert reasons
    assert any("when_to_use" in r for r in reasons)


def test_all_bootstrap_types_pass_the_meta_schema() -> None:
    yml_files = sorted([*_PACKS.glob("*/ontology/*.yml"), *(_PACKS.parent / "core").glob("ontology/*.yml")])
    # kernel (16) + k (6 overrides/additions) + the core `ask` and `profile` (ADR 0037) = 24
    # shipped kind definitions.
    assert len(yml_files) == 24, f"expected 24 shipped kind files, found {len(yml_files)}"
    for path in yml_files:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert validate_type_definition(raw) == [], f"{path.name} failed the meta-schema"


def test_nested_fields_accepted() -> None:
    reasons = validate_type_definition(
        {
            "name": "company",
            "file_pattern": "Companies/{id}-{slug}/README.md",
            "shape": "container",
            "when_to_use": "An org you work with.",
            "fields": [
                {
                    "name": "statements",
                    "type": "list[object]",
                    "fields": [
                        {"name": "content", "type": "string", "required": True},
                        {"name": "link", "type": "string"},
                    ],
                }
            ],
        },
    )
    assert reasons == []


def test_nested_bad_subfield_token_rejected() -> None:
    reasons = validate_type_definition(
        {
            "name": "bad",
            "file_pattern": "Bad/{slug}.md",
            "shape": "leaf",
            "when_to_use": "x",
            "fields": [{"name": "o", "type": "object", "fields": [{"name": "s", "type": "flurb"}]}],
        },
    )
    assert reasons and any("flurb" in r for r in reasons)


def test_supports_statements_is_reported_whatever_its_value() -> None:
    reasons = validate_type_definition(
        {"name": "bad", "file_pattern": "Bad/{slug}.md", "shape": "leaf", "when_to_use": "x", "supports_statements": "yes"}
    )
    assert reasons and any("supports_statements" in r for r in reasons)


def test_body_is_a_reserved_field_name() -> None:
    """A type declaring a frontmatter field named `body` would give one entity two.

    `EntityType.body` already holds a POLICY for the body (optional | expected | none |
    derived), so the body is a declared slot; a same-named frontmatter field leaves
    nothing deciding which one a reader gets.
    """
    base = {"name": "t", "file_pattern": "T/{id}.md", "shape": "leaf", "when_to_use": "x"}
    reasons = validate_type_definition({**base, "fields": [{"name": "body", "type": "string"}]})
    assert any("reserved name" in r for r in reasons), reasons
    assert validate_type_definition({**base, "fields": [{"name": "title", "type": "string"}]}) == []


# --- domain time (02-time-and-order §5.1) ------------------------------------

_TIMED_FIELDS = [{"name": "recorded_at", "type": "datetime"}, {"name": "fetched", "type": "datetime"}, {"name": "tz", "type": "string"}]
_TIMED = {
    "name": "call",
    "file_pattern": "Calls/{slug}.md",
    "shape": "leaf",
    "when_to_use": "A recorded conversation.",
    "fields": _TIMED_FIELDS,
}


def test_time_naming_a_datetime_field_is_accepted() -> None:
    assert validate_type_definition({**_TIMED, "time": "recorded_at"}) == []
    assert validate_type_definition({**_TIMED, "time": ["recorded_at", "fetched"]}) == []


def test_time_naming_a_non_datetime_field_is_refused() -> None:
    reasons = validate_type_definition({**_TIMED, "time": "tz"})
    assert any("time" in r and "tz" in r and "datetime" in r for r in reasons), reasons


def test_time_naming_an_undeclared_field_is_refused() -> None:
    reasons = validate_type_definition({**_TIMED, "time": "started"})
    assert any("time" in r and "started" in r for r in reasons), reasons


def test_a_kind_cannot_declare_a_field_named_when() -> None:
    """`when` is the virtual domain-time field every kind answers to in a query."""
    reasons = validate_type_definition({**_TIMED, "fields": [*_TIMED_FIELDS, {"name": "when", "type": "datetime"}]})
    assert any("'when'" in r and "reserved" in r for r in reasons), reasons


def test_every_bundled_time_key_names_a_datetime_field() -> None:
    timed: list[str] = []
    for path in sorted(_PACKS.glob("*/ontology/*.yml")):
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert [r for r in validate_type_definition(raw) if r.startswith("time")] == [], path
        if "time" in raw:
            timed.append(f"{path.parent.parent.name}/{raw['name']}")
    assert {"kernel/call", "kernel/capture", "kernel/decision", "kernel/journal", "kernel/source", "k/source"} <= set(timed)


# --- summary (ontology-engine: a kind may declare the fields that summarize it) ---------

_SUMMARIZED_FIELDS = [
    {"name": "title", "type": "string", "required": True},
    {"name": "status", "type": "string"},
    {"name": "horizon", "type": "string", "enum": ["bounded", "ongoing"]},
    {"name": "part_of", "type": "link[project]"},
    {"name": "owner", "type": "link[person]"},
    {"name": "team", "type": "list[link[person]]"},
    {"name": "budget", "type": "object", "fields": [{"name": "amount", "type": "int"}]},
]
_SUMMARIZED = {
    "name": "project",
    "file_pattern": "Projects/{id}-{slug}/README.md",
    "shape": "container",
    "when_to_use": "An undertaking.",
    "fields": _SUMMARIZED_FIELDS,
}


def _summary_reasons(summary: list[str]) -> list[str]:
    return [r for r in validate_type_definition({**_SUMMARIZED, "summary": summary}) if r.startswith("summary")]


def test_a_summary_of_scalar_and_link_fields_is_accepted() -> None:
    assert validate_type_definition({**_SUMMARIZED, "summary": ["status", "horizon", "part_of"]}) == []


def test_a_list_field_in_a_summary_is_refused_naming_it() -> None:
    reasons = _summary_reasons(["status", "team"])
    assert len(reasons) == 1
    assert "'team'" in reasons[0]


def test_an_object_or_undeclared_field_in_a_summary_is_refused_naming_it() -> None:
    assert any("'budget'" in r for r in _summary_reasons(["budget"]))
    assert any("'stage'" in r for r in _summary_reasons(["stage"]))


def test_a_fifth_summary_entry_is_refused_naming_it() -> None:
    reasons = _summary_reasons(["status", "horizon", "part_of", "owner", "title"])
    assert len(reasons) == 1
    assert "'title'" in reasons[0]


def test_bundled_kinds_declare_a_valid_summary_with_domain_time_first() -> None:
    summarized: set[str] = set()
    for path in sorted(_PACKS.glob("*/ontology/*.yml")):
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert [r for r in validate_type_definition(raw) if r.startswith("summary")] == [], path
        if "summary" not in raw:
            continue
        summarized.add(raw["name"])
        if isinstance(raw.get("time"), str):
            assert raw["summary"][0] == raw["time"], path
    assert {"project", "research", "call", "decision", "signal", "capture"} <= summarized


# --- classes (ontology-engine: an enum may group its values into lifecycle classes) -----

_CAPTURE_STATUS = ["new", "parked", "triaged", "absorbed", "dropped"]


def _with_classes(classes: dict[str, list[str]]) -> list[str]:
    status = {"name": "status", "type": "string", "enum": _CAPTURE_STATUS, "classes": classes}
    return validate_type_definition(
        {"name": "capture", "file_pattern": "Inbox/{id}-{slug}.md", "shape": "leaf", "when_to_use": "Arrived unsorted.", "fields": [status]}
    )


def test_classes_over_enum_values_are_accepted() -> None:
    assert _with_classes({"open": ["new", "parked"], "done": ["triaged", "absorbed", "dropped"]}) == []


def test_a_class_value_outside_the_enum_is_refused_naming_it() -> None:
    reasons = _with_classes({"open": ["new", "parked"], "done": ["archived"]})
    assert len(reasons) == 1
    assert "'archived'" in reasons[0]


def test_a_value_in_two_classes_is_refused_naming_it() -> None:
    reasons = _with_classes({"open": ["new", "parked"], "done": ["new", "dropped"]})
    assert len(reasons) == 1
    assert "'new'" in reasons[0]


def test_bundled_status_enums_declare_valid_classes() -> None:
    for path in sorted(_PACKS.glob("*/ontology/*.yml")):
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert [r for r in validate_type_definition(raw) if "classes" in r] == [], path
        for field in raw.get("fields") or []:
            if field.get("name") == "status" and field.get("enum"):
                assert field.get("classes"), f"{path}: status enum without classes"
