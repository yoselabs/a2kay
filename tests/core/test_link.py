"""The link codec: every stored spelling a vault holds parses into one ``Link`` (links-as-values D1/D2/D8)."""

from __future__ import annotations

import pytest

from a2kay.core.link import Link, iter_links, parse_link, parse_link_fields, render_link, render_link_fields
from a2kay.core.schema import FieldSpec
from a2kay.core.uri import EntityURI
from tests._helpers import statements_field

KINDS = frozenset({"company", "person", "source"})
ACME = EntityURI(type="company", id="85")
EMPLOYER = FieldSpec(name="employer", type="list[link[company]]")
MANAGER = FieldSpec(name="manager", type="link[person]")
ROLE = FieldSpec(name="role", type="string")
SPECS = (EMPLOYER, MANAGER, ROLE, statements_field())


@pytest.mark.parametrize(
    ("raw", "expected", "bare"),
    [
        ("[[company/85|Acme]]", Link(ref=ACME, text="Acme"), False),
        ("[[company/085]]", Link(ref=ACME, text=""), False),
        ("[[Acme]]", Link(ref=None, text="Acme"), False),
        ("[[Acme|Acme Co]]", Link(ref=None, text="Acme"), False),
        ("Acme", Link(ref=None, text="Acme"), True),
        ("company/85", Link(ref=ACME, text=""), True),
        ("  Acme  ", Link(ref=None, text="Acme"), True),
        (["Robin Vale"], Link(ref=None, text="Robin Vale"), False),  # unquoted YAML [[Robin Vale]]
        ("kay://entity/company/85", Link(ref=ACME, text=""), True),
        ({"ref": "company/85", "title": "Acme"}, Link(ref=ACME, text="Acme"), False),
        ({"ref": None, "title": "Acme"}, Link(ref=None, text="Acme"), False),
    ],
)
def test_every_stored_spelling_parses(raw: object, expected: Link, bare: bool) -> None:
    link = parse_link(raw, KINDS)
    assert link == expected
    assert link is not None
    assert link.bare is bare


def test_a_slash_whose_prefix_is_not_a_kind_is_a_name() -> None:
    assert parse_link("R&D/Ops", KINDS) == Link(ref=None, text="R&D/Ops")
    assert parse_link("notes/ops", KINDS) == Link(ref=None, text="notes/ops")
    assert parse_link("[[notes/ops]]", KINDS) == Link(ref=None, text="notes/ops")


@pytest.mark.parametrize("raw", ["", "   ", "[[Acme", "Acme]]", "[[]]", {"ref": None, "title": ""}, {}, 5, None, ["a", "b"], [["x"]]])
def test_a_value_that_is_not_a_link_does_not_parse(raw: object) -> None:
    assert parse_link(raw, KINDS) is None


def test_origin_follows_how_it_was_stored() -> None:
    wikilink = parse_link("[[Acme]]", KINDS)
    bare = parse_link("Acme", KINDS)
    assert wikilink is not None
    assert bare is not None
    assert not wikilink.bare
    assert bare.bare
    assert wikilink == bare  # how it was stored is not part of what it is


def test_render_bound_is_anchored_on_type_id_with_title() -> None:
    assert render_link(Link(ref=ACME, text="Acme")) == "[[company/85|Acme]]"
    assert render_link(Link(ref=EntityURI(type="company", id="085"), text="Acme")) == "[[company/85|Acme]]"


@pytest.mark.parametrize(
    ("link", "rendered"),
    [
        pytest.param(Link(ref=ACME, text=""), "[[company/85]]", id="bound-without-title-is-the-anchor-alone"),
        pytest.param(Link(ref=ACME, text="Acme | [Holdings]"), "[[company/85|Acme Holdings]]", id="strips-pipe-and-brackets-from-display"),
        pytest.param(Link(ref=None, text="Fabrikam"), "[[Fabrikam]]", id="waiting-is-the-text-as-written"),
    ],
)
def test_render_writes_the_stored_form(link: Link, rendered: str) -> None:
    assert render_link(link) == rendered


@pytest.mark.parametrize(
    "link",
    [Link(ref=ACME, text="Acme"), Link(ref=ACME, text=""), Link(ref=None, text="Fabrikam"), Link(ref=None, text="R&D/Ops")],
)
def test_render_then_parse_is_stable(link: Link) -> None:
    rendered = render_link(link)
    again = parse_link(rendered, KINDS)
    assert again == link
    assert again is not None
    assert render_link(again) == rendered


def test_anchor_is_what_an_edge_keys_on() -> None:
    assert Link(ref=ACME, text="Acme").anchor == "company/85"
    assert Link(ref=None, text="Acme").anchor == "Acme"


def test_stored_keeps_a_bare_value_as_written() -> None:
    bare = parse_link("Acme", KINDS)
    assert bare is not None
    assert bare.stored == "Acme"
    assert Link(ref=ACME, text="Acme").stored == "[[company/85|Acme]]"


# --- fields: a link field's values, top level and inside inline items ---------------


def test_list_and_scalar_link_fields_parse_and_other_fields_stay() -> None:
    fields = {"employer": ["[[company/85|Acme]]", "Fabrikam"], "manager": "[[Robin Vale]]", "role": "CTO"}
    parsed = parse_link_fields(SPECS, fields, KINDS)
    assert parsed["employer"] == [Link(ref=ACME, text="Acme"), Link(ref=None, text="Fabrikam")]
    assert parsed["manager"] == Link(ref=None, text="Robin Vale")
    assert parsed["role"] == "CTO"


def test_unquoted_yaml_wikilink_parses_for_a_scalar_and_a_list_field() -> None:
    # `manager: [[Robin Vale]]` and `employer: [[Acme]]` unquoted load as a list holding a list.
    parsed = parse_link_fields(SPECS, {"manager": [["Robin Vale"]], "employer": [["Acme"]]}, KINDS)
    assert parsed["manager"] == Link(ref=None, text="Robin Vale")
    assert parsed["employer"] == [Link(ref=None, text="Acme")]


def test_inline_item_link_fields_parse() -> None:
    item = {"content": "employer since 2017", "evidence": ["[[source/7|Acme contract]]"]}
    parsed = parse_link_fields(SPECS, {"statements": [item]}, KINDS)
    assert parsed["statements"][0]["evidence"] == [Link(ref=EntityURI(type="source", id="7"), text="Acme contract")]
    assert parsed["statements"][0]["content"] == "employer since 2017"


def test_an_unreadable_value_is_left_as_it_was() -> None:
    parsed = parse_link_fields(SPECS, {"employer": ["", "[[Acme"]}, KINDS)
    assert parsed["employer"] == ["", "[[Acme"]


def test_iter_links_names_where_each_value_sits() -> None:
    fields = {"employer": ["Acme", "[[x"], "statements": [{"content": "c", "evidence": ["Acme contract"]}]}
    parsed = parse_link_fields(SPECS, fields, KINDS)
    found = [(where, spec.name, value) for where, spec, value in iter_links(SPECS, parsed)]
    assert found == [
        ("employer", "employer", Link(ref=None, text="Acme")),
        ("employer", "employer", "[[x"),
        ("statements.0.evidence", "evidence", Link(ref=None, text="Acme contract")),
    ]


def test_render_fields_writes_each_link_in_its_stored_form() -> None:
    fields = {
        "employer": [Link(ref=ACME, text="Acme"), Link(ref=None, text="Fabrikam")],
        "manager": Link(ref=None, text="Robin Vale"),
        "role": "CTO",
        "statements": [{"content": "c", "evidence": [Link(ref=EntityURI(type="source", id="7"), text="Acme contract")]}],
    }
    assert render_link_fields(fields) == {
        "employer": ["[[company/85|Acme]]", "[[Fabrikam]]"],
        "manager": "[[Robin Vale]]",
        "role": "CTO",
        "statements": [{"content": "c", "evidence": ["[[source/7|Acme contract]]"]}],
    }
