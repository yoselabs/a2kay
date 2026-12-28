"""``core/calls/call_attribution.py``: which projects, companies and people a call may be about (a2kay-cc0s.2)."""

from __future__ import annotations

import pytest

from a2kay.core.calls import call_attribution as attribution
from a2kay.core.calls.call_attribution import Candidate, Known

_FABRIKAM = Known("org/fabrikam", "FabriKam")
_NORTHWIND = Known("project/northwind", "Northwind — Tailspin.ai Agentic Payments Workshop")
_WINGTIP = Known("project/wingtip-toys", "Wingtip Toys AI adoption", ("WTT",))


def _no_search(_text: str, _kind: str) -> list[str]:
    return []


def _find(event: str | None, opening: str, known: list[Known], search: attribution.Search = _no_search) -> list[Candidate]:
    return attribution.candidates(event_title=event, opening=opening, known=known, search=search)


@pytest.mark.parametrize(
    ("event", "opening", "via"),
    [
        ("Sync-up - Pre kick off - Fabri Kam", "", ("title",)),  # spoken with a space, stored without one
        ("FABRIKAM kickoff", "", ("title",)),
        (None, "Hello. Let us start with Fabri Kam today.", ("opening",)),
        ("Fabri Kam", "and the Fabri Kam team", ("title", "opening")),
    ],
)
def test_a_name_is_found_however_it_is_spaced_or_cased(event: str | None, opening: str, via: tuple[str, ...]) -> None:
    assert _find(event, opening, [_FABRIKAM]) == [Candidate("org/fabrikam", via)]


def test_diacritics_are_folded() -> None:
    assert _find("Café Woodgrove", "", [Known("org/cafe-woodgrove", "Cafe Woodgrove")]) == [Candidate("org/cafe-woodgrove", ("title",))]


@pytest.mark.parametrize("aliases", [("PROSEWARE Cloud",), "PROSEWARE Cloud"])
def test_an_alias_may_be_one_string_or_a_list(aliases: tuple[str, ...] | str) -> None:
    known = Known("org/fabrikam", "FabriKam", aliases)
    assert _find("Proseware cloud review", "", [known]) == [Candidate("org/fabrikam", ("title",))]


@pytest.mark.parametrize(
    "known",
    [_NORTHWIND, Known("project/northwind", "Northwind (internal) — Rapid Delivery")],  # a bracket ends the head as a dash does
)
def test_the_head_of_a_title_names_the_project(known: Known) -> None:
    assert _find(None, "we discussed Northwind pricing", [known]) == [Candidate("project/northwind", ("opening",))]


def test_a_short_all_caps_alias_is_enough() -> None:
    assert _find("WTT", "", [_WINGTIP]) == [Candidate("project/wingtip-toys", ("title",))]


@pytest.mark.parametrize("name", ["Sync", "Weekly call", "the", "Project", "ab"])
def test_a_generic_or_tiny_name_is_never_a_hit(name: str) -> None:
    assert _find("Sync - weekly call - the project", "", [Known("project/x", name)]) == []


def test_a_name_is_not_found_inside_a_longer_word() -> None:
    assert _find(None, "prefabrikam fabrikams", [_FABRIKAM]) == []


def test_only_the_opening_is_read() -> None:
    opening = "x" * 100 + " Fabri Kam"
    assert attribution.candidates(event_title=None, opening=opening, known=[_FABRIKAM], search=_no_search, opening_chars=50) == []


def test_search_results_follow_the_name_hits_without_repeats() -> None:
    def search(_text: str, kind: str) -> list[str]:
        return {"project": ["project/found-by-search", "project/northwind"], "org": ["org/fabrikam"], "person": []}[kind]

    got = _find("Fabri Kam", "Northwind", [_FABRIKAM, _NORTHWIND], search)
    assert got == [
        Candidate("org/fabrikam", ("title", "search")),
        Candidate("project/northwind", ("opening", "search")),
        Candidate("project/found-by-search", ("search",)),
    ]


def test_title_hits_come_before_opening_hits_before_search_only() -> None:
    known = [_NORTHWIND, _FABRIKAM]
    got = _find("Fabri Kam", "Northwind", known, lambda _t, kind: ["person/ann"] if kind == "person" else [])
    assert [c.ref for c in got] == ["org/fabrikam", "project/northwind", "person/ann"]


def test_search_is_asked_per_kind_with_the_title_and_with_the_opening() -> None:
    asked: list[tuple[str, str]] = []

    def search(text: str, kind: str) -> list[str]:
        asked.append((kind, text))
        return []

    _find("Quarterly review", "Hello there", [], search)
    assert sorted(asked) == sorted([(kind, text) for kind in ("project", "org", "person") for text in ("Quarterly review", "Hello there")])


def test_search_is_not_asked_for_what_is_missing() -> None:
    asked: list[str] = []

    def search(text: str, _kind: str) -> list[str]:
        asked.append(text)
        return []

    _find(None, "  ", [], search)
    assert asked == []


def test_each_kind_is_capped_at_the_best_few_search_results() -> None:
    def search(_t: str, kind: str) -> list[str]:
        return [f"{kind}/n{i}" for i in range(10)]

    got = attribution.candidates(event_title="x", opening="", known=[], search=search, per_kind=2)
    assert [c.ref for c in got] == ["project/n0", "project/n1", "org/n0", "org/n1", "person/n0", "person/n1"]
