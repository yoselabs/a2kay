"""Meta-schema validates type definitions (Change 2, group 3)."""

from __future__ import annotations

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from a2kay.core.meta_schema import validate_type_definition

_PLUGINS = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "plugins"
_YAML = YAML(typ="safe")


def test_unknown_type_token_rejected() -> None:
    reasons = validate_type_definition(
        {
            "name": "bad",
            "file_pattern": "Bad/{slug}.md",
            "id": {"type": "slug"},
            "shape": "leaf",
            "fields": [{"name": "x", "type": "flurb"}],
        },
    )
    assert reasons
    assert any("flurb" in r or "type" in r.lower() for r in reasons)


_DOC = {
    "name": "doc",
    "file_pattern": "Docs/{slug}.md",
    "id": {"type": "slug"},
    "shape": "leaf",
    "when_to_use": "A produced deliverable.",
}


@pytest.mark.parametrize(
    "definition",
    [
        pytest.param(
            {
                "name": "bad",
                "file_pattern": "Bad/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "fields": [{"name": "x", "enum": "active"}],
            },
            id="non-array-enum",
        ),
        pytest.param(
            {
                "name": "bad",
                "file_pattern": "Bad/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "fields": [{"name": "x", "enum": []}],
            },
            id="empty-enum",
        ),
        pytest.param(
            {
                "name": "bad",
                "file_pattern": "Bad/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "parents": "project",
            },
            id="parents-not-a-list",
        ),
        pytest.param(
            {
                "name": "bad",
                "file_pattern": "Bad/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "fields": [{"name": "x", "type": "int", "max_length": 5}],
            },
            id="max-length-on-a-number",
        ),
        pytest.param(
            {
                "name": "bad",
                "file_pattern": "Bad/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "fields": [{"name": "x", "type": "string", "max_length": 0}],
            },
            id="max-length-zero",
        ),
        pytest.param(
            {
                "name": "bad",
                "file_pattern": "Bad/{id}.md",
                "id": {"type": "number", "max_length": 5},
                "shape": "leaf",
            },
            id="id-max-length-on-a-number-id",
        ),
    ],
)
def test_a_malformed_definition_is_rejected(definition: dict[str, object]) -> None:
    assert validate_type_definition(definition)


@pytest.mark.parametrize(
    "definition",
    [
        pytest.param(
            {
                "name": "widget",
                "file_pattern": "Widgets/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "Reach for a widget when you need a widget.",
                "fields": [{"name": "status", "type": "string", "enum": ["a", "b"]}],
            },
            id="well-formed-type",
        ),
        pytest.param(
            {
                "name": "org",
                "file_pattern": "Orgs/{id}-{slug}/README.md",
                "id": {"type": "number"},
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
            id="nested-fields",
        ),
        pytest.param(
            {**_DOC, "fields": [{"name": "derived_from"}, {"name": "source_lost"}], "anchors": ["derived_from", "source_lost"]},
            id="anchors-the-kind-declares",
        ),
        pytest.param(
            {**_DOC, "id": {"type": "slug", "max_length": 64}, "fields": [{"name": "description", "type": "string", "max_length": 200}]},
            id="max-length-on-a-string-field-and-a-slug-id",
        ),
    ],
)
def test_a_well_formed_definition_is_accepted(definition: dict[str, object]) -> None:
    assert validate_type_definition(definition) == []


@pytest.mark.parametrize(
    ("definition", "named"),
    [
        # lean-ontology D-4: every type MUST declare a non-empty `when_to_use`.
        pytest.param(
            {"name": "bad", "file_pattern": "Bad/{slug}.md", "id": {"type": "slug"}, "shape": "leaf"},
            "when_to_use",
            id="missing-when-to-use",
        ),
        pytest.param(
            {"name": "bad", "file_pattern": "Bad/{slug}.md", "id": {"type": "slug"}, "shape": "leaf", "when_to_use": ""},
            "when_to_use",
            id="empty-when-to-use",
        ),
        pytest.param(
            {
                "name": "bad",
                "file_pattern": "Bad/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "x",
                "fields": [{"name": "o", "type": "object", "fields": [{"name": "s", "type": "flurb"}]}],
            },
            "flurb",
            id="nested-bad-subfield-token",
        ),
        pytest.param({**_DOC, "body": "sometimes"}, "body", id="an-unknown-body-policy"),
        pytest.param(
            {**_DOC, "fields": [{"name": "status"}], "conditions": [{"when": {"status": "x"}, "body": "optional"}]},
            "body: optional relaxes",
            id="body-optional-on-a-kind-that-expects-none",
        ),
        pytest.param(
            {**_DOC, "body": "expected", "fields": [{"name": "status"}], "conditions": [{"when": {"status": "x"}, "body": "empty"}]},
            "conditions.0.body",
            id="a-condition-body-other-than-optional",
        ),
        pytest.param(
            {**_DOC, "fields": [{"name": "derived_from"}], "anchors": ["derived_from", "source_lost"]},
            "anchors:'source_lost'",
            id="an-anchor-the-kind-does-not-declare",
        ),
    ],
)
def test_a_malformed_definition_is_refused_naming_the_problem(definition: dict[str, object], named: str) -> None:
    reasons = validate_type_definition(definition)
    assert reasons
    assert any(named in r for r in reasons)


def test_all_bootstrap_types_pass_the_meta_schema() -> None:
    yml_files = sorted([*_PLUGINS.glob("*/ontology/*.yml"), *(_PLUGINS.parent / "core").glob("ontology/*.yml")])
    # kernel (17, and the inline `record` and `speaker`) + the core `ask` and `profile` (ADR 0037)
    # = 21 shipped kind definitions;
    # the numbered test plugin's kinds are held to the same schema.
    yml_files += sorted((Path(__file__).resolve().parents[1] / "fixture_plugins" / "numbered" / "ontology").glob("*.yml"))
    assert len(yml_files) == 26 + 6, f"expected 26 shipped and 6 numbered kind files, found {len(yml_files)}"
    for path in yml_files:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert validate_type_definition(raw) == [], f"{path.name} failed the meta-schema"


def test_body_is_a_reserved_field_name() -> None:
    """A type declaring a frontmatter field named `body` would give one entity two.

    `EntityType.body` already holds a POLICY for the body (optional | expected | none |
    derived), so the body is a declared slot; a same-named frontmatter field leaves
    nothing deciding which one a reader gets.
    """
    base = {"name": "t", "file_pattern": "T/{id}.md", "id": {"type": "number"}, "shape": "leaf", "when_to_use": "x"}
    reasons = validate_type_definition({**base, "fields": [{"name": "body", "type": "string"}]})
    assert any("reserved name" in r for r in reasons), reasons
    assert validate_type_definition({**base, "fields": [{"name": "title", "type": "string"}]}) == []


# --- domain time (02-time-and-order §5.1) ------------------------------------

_TIMED_FIELDS = [{"name": "started_at", "type": "datetime"}, {"name": "fetched", "type": "datetime"}, {"name": "tz", "type": "string"}]
_TIMED = {
    "name": "conversation",
    "file_pattern": "Conversations/{slug}.md",
    "id": {"type": "slug"},
    "shape": "leaf",
    "when_to_use": "A recorded conversation.",
    "fields": _TIMED_FIELDS,
}


def test_time_naming_a_datetime_field_is_accepted() -> None:
    assert validate_type_definition({**_TIMED, "time": "started_at"}) == []
    assert validate_type_definition({**_TIMED, "time": ["started_at", "fetched"]}) == []


@pytest.mark.parametrize(
    ("time", "needles"),
    [
        pytest.param("tz", ("time", "tz", "datetime"), id="a-non-datetime-field"),
        pytest.param("started", ("time", "started"), id="an-undeclared-field"),
    ],
)
def test_time_naming_a_field_that_is_not_a_declared_datetime_is_refused(time: str, needles: tuple[str, ...]) -> None:
    reasons = validate_type_definition({**_TIMED, "time": time})
    assert any(all(n in r for n in needles) for r in reasons), reasons


@pytest.mark.parametrize("name", ["when", "unmatched_speakers"])
def test_a_kind_cannot_declare_a_field_named_when(name: str) -> None:
    """Computed query fields cannot be shadowed by an authored field."""
    reasons = validate_type_definition({**_TIMED, "fields": [*_TIMED_FIELDS, {"name": name, "type": "datetime"}]})
    assert any(f"'{name}'" in r and "reserved" in r for r in reasons), reasons


def test_every_bundled_time_key_names_a_datetime_field() -> None:
    timed: list[str] = []
    for path in sorted(_PLUGINS.glob("*/ontology/*.yml")):
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert [r for r in validate_type_definition(raw) if r.startswith("time")] == [], path
        if "time" in raw:
            timed.append(f"{path.parent.parent.name}/{raw['name']}")
    assert {"kernel/conversation", "kernel/inbox", "kernel/decision", "kernel/journal", "kernel/source"} <= set(timed)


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
    "id": {"type": "number"},
    "shape": "container",
    "when_to_use": "An undertaking.",
    "fields": _SUMMARIZED_FIELDS,
}


def _summary_reasons(summary: list[str]) -> list[str]:
    return [r for r in validate_type_definition({**_SUMMARIZED, "summary": summary}) if r.startswith("summary")]


def test_a_summary_of_scalar_and_link_fields_is_accepted() -> None:
    assert validate_type_definition({**_SUMMARIZED, "summary": ["status", "horizon", "part_of"]}) == []


@pytest.mark.parametrize(
    ("summary", "named"),
    [
        pytest.param(["status", "team"], "'team'", id="a-list-field"),
        pytest.param(["status", "horizon", "part_of", "owner", "title"], "'title'", id="a-fifth-entry"),
    ],
)
def test_a_summary_entry_past_the_rules_is_refused_naming_it(summary: list[str], named: str) -> None:
    reasons = _summary_reasons(summary)
    assert len(reasons) == 1
    assert named in reasons[0]


def test_an_object_or_undeclared_field_in_a_summary_is_refused_naming_it() -> None:
    assert any("'budget'" in r for r in _summary_reasons(["budget"]))
    assert any("'stage'" in r for r in _summary_reasons(["stage"]))


def test_bundled_kinds_declare_a_valid_summary_with_domain_time_first() -> None:
    summarized: set[str] = set()
    for path in sorted(_PLUGINS.glob("*/ontology/*.yml")):
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert [r for r in validate_type_definition(raw) if r.startswith("summary")] == [], path
        if "summary" not in raw:
            continue
        summarized.add(raw["name"])
        if isinstance(raw.get("time"), str):
            assert raw["summary"][0] == raw["time"], path
    assert {"project", "research", "conversation", "decision", "observation", "inbox"} <= summarized


# --- classes (ontology-engine: an enum may group its values into lifecycle classes) -----

_INBOX_STATUS = ["new", "parked", "triaged", "absorbed", "dropped"]


def _with_classes(classes: dict[str, list[str]]) -> list[str]:
    status = {"name": "status", "type": "string", "enum": _INBOX_STATUS, "classes": classes}
    return validate_type_definition(
        {
            "name": "inbox",
            "file_pattern": "Inbox/{id}-{slug}.md",
            "id": {"type": "number"},
            "shape": "leaf",
            "when_to_use": "Arrived unsorted.",
            "fields": [status],
        }
    )


def test_classes_over_enum_values_are_accepted() -> None:
    assert _with_classes({"open": ["new", "parked"], "done": ["triaged", "absorbed", "dropped"]}) == []


@pytest.mark.parametrize(
    ("classes", "named"),
    [
        pytest.param({"open": ["new", "parked"], "done": ["archived"]}, "'archived'", id="a-value-outside-the-enum"),
        pytest.param({"open": ["new", "parked"], "done": ["new", "dropped"]}, "'new'", id="a-value-in-two-classes"),
    ],
)
def test_a_bad_class_value_is_refused_naming_it(classes: dict[str, list[str]], named: str) -> None:
    reasons = _with_classes(classes)
    assert len(reasons) == 1
    assert named in reasons[0]


def test_bundled_status_enums_declare_valid_classes() -> None:
    for path in sorted(_PLUGINS.glob("*/ontology/*.yml")):
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert [r for r in validate_type_definition(raw) if "classes" in r] == [], path
        for field in raw.get("fields") or []:
            if field.get("name") == "status" and field.get("enum"):
                assert field.get("classes"), f"{path}: status enum without classes"


_KIND = {"name": "thing", "file_pattern": "Things/{id}-{slug}.md", "shape": "leaf", "when_to_use": "x"}


def test_a_kind_without_an_id_is_refused() -> None:
    assert any("'id' is a required property" in r for r in validate_type_definition(_KIND))


@pytest.mark.parametrize(
    ("id_type", "pattern", "named"),
    [
        pytest.param("number", "Things/{slug}.md", "no {id}", id="a-number-is-written-in-the-name"),
        pytest.param("slug", "Things/fixed.md", "neither {slug} nor {id}", id="a-slug-is-written-in-the-name"),
    ],
)
def test_an_id_type_needs_its_slot_in_the_pattern(id_type: str, pattern: str, named: str) -> None:
    reasons = validate_type_definition({**_KIND, "id": {"type": id_type}, "file_pattern": pattern})
    assert any(named in r for r in reasons)


def test_an_id_is_not_scoped() -> None:
    assert validate_type_definition({**_KIND, "id": {"type": "number", "scope": "parent"}})


_ROUTE = {"ask": "The latest", "verb": "find", "args": {"order": "-when", "limit": 5}}


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ({"group": "work", "routes": [_ROUTE]}, None),
        ({"group": ""}, "group"),
        ({"routes": [{"ask": "The latest"}]}, "verb"),
        ({"routes": [{"verb": "find"}]}, "ask"),
        ({"routes": [_ROUTE, _ROUTE, _ROUTE, _ROUTE]}, "at most 3"),
        ({"routes": [{**_ROUTE, "args": ["order"]}]}, "args"),
    ],
)
def test_a_kinds_group_and_routes_are_checked(extra: dict[str, object], reason: str | None) -> None:
    reasons = validate_type_definition({**_DOC, **extra})
    if reason is None:
        assert reasons == []
    else:
        assert any(reason in r for r in reasons), reasons


# --- ui hints (ADR 0082): what the owner UI may be told about a kind, checked against the kind's own fields -----------------

_UI_KIND = {
    **_DOC,
    "fields": [
        {"name": "title", "type": "string"},
        {"name": "status", "type": "string", "enum": ["open", "done"], "classes": {"live": ["open"], "done": ["done"]}},
        {"name": "owner", "type": "string"},
        {"name": "due", "type": "datetime"},
        {"name": "started_at", "type": "datetime"},
        {"name": "ended_at", "type": "datetime"},
        {"name": "duration_sec", "type": "int", "ui": {"format": "duration"}},
    ],
}


def _ui_reasons(ui: object) -> list[str]:
    return [r for r in validate_type_definition({**_UI_KIND, "ui": ui}) if r.startswith("ui")]


def test_a_full_ui_block_is_accepted() -> None:
    ui = {
        "order": ["status", "owner"],
        "together": [["started_at", "ended_at", "duration_sec"]],
        "hide": ["title"],
        "options": {"board": "status", "sort": "-started_at", "calendar": False},
        "queue": {"status": "status", "waiting": "live", "owner": "owner", "due": "due"},
    }
    assert validate_type_definition({**_UI_KIND, "ui": ui}) == []


def test_a_queue_that_waits_while_a_field_is_empty_needs_no_owner() -> None:
    assert validate_type_definition({**_UI_KIND, "ui": {"queue": {"empty": "due"}}}) == []


@pytest.mark.parametrize(
    ("ui", "named"),
    [
        pytest.param({"colour": "red"}, "colour", id="a-look-is-not-a-hint"),
        pytest.param({"together": [["started_at", "nope"]]}, "nope", id="together-unknown-field"),
        pytest.param({"together": [["started_at"]]}, "together", id="together-needs-two"),
        pytest.param({"together": [["started_at", "ended_at"], ["ended_at", "due"]]}, "ended_at", id="field-in-two-groups"),
        pytest.param({"options": {"board": "title"}}, "title", id="board-needs-an-enum"),
        pytest.param({"options": {"sort": "-nope"}}, "nope", id="sort-unknown-field"),
        pytest.param({"options": {"calendar": "yes"}}, "calendar", id="calendar-is-a-bool"),
        pytest.param({"queue": {"status": "nope", "waiting": "live", "owner": "owner"}}, "nope", id="queue-status-unknown"),
        pytest.param({"queue": {"status": "status", "waiting": "gone", "owner": "owner"}}, "gone", id="queue-class-unknown"),
        pytest.param({"queue": {"status": "status", "waiting": "live", "owner": "nope"}}, "nope", id="queue-owner-unknown"),
        pytest.param(
            {"queue": {"status": "status", "waiting": "live", "owner": "owner", "due": "title"}}, "title", id="queue-due-not-a-datetime"
        ),
        pytest.param({"queue": {"status": "status", "owner": "owner"}}, "waiting", id="queue-needs-waiting"),
        pytest.param({"queue": {"empty": "nope"}}, "nope", id="queue-empty-unknown-field"),
        pytest.param({"queue": {"empty": "due", "status": "status", "waiting": "live"}}, "exactly one", id="queue-both-ways"),
        pytest.param({"queue": {"owner": "owner"}}, "exactly one", id="queue-neither-way"),
        pytest.param({"order": ["status", "status"]}, "status", id="order-repeats"),
    ],
)
def test_a_ui_hint_the_kind_cannot_honour_is_refused_naming_it(ui: object, named: str) -> None:
    reasons = _ui_reasons(ui)
    assert reasons, "the hint was accepted"
    assert any(named in r for r in reasons), reasons


@pytest.mark.parametrize(
    ("field", "named"),
    [
        pytest.param({"name": "title", "type": "string", "ui": {"format": "duration"}}, "title", id="duration-on-a-string"),
        pytest.param({"name": "n", "type": "int", "ui": {"format": "percent"}}, "percent", id="unknown-format"),
        pytest.param({"name": "n", "type": "int", "ui": {"look": "big"}}, "look", id="unknown-field-hint"),
    ],
)
def test_a_field_hint_that_does_not_fit_the_field_is_refused(field: dict[str, object], named: str) -> None:
    reasons = [r for r in validate_type_definition({**_DOC, "fields": [field]}) if "ui" in r]
    assert reasons, "the hint was accepted"
    assert any(named in r for r in reasons), reasons
