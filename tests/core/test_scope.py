"""Lexical resolution of names: the writer's scope outward, never identity (ADR 0050)."""

from __future__ import annotations

from a2kay.core.scope import choose

_TWO_PROJECTS = {"decision/1": "project/7", "decision/2": "project/14"}


def test_the_writers_own_scope_wins() -> None:
    assert choose(_TWO_PROJECTS, levels=["project/14", ""]) == ("decision/2", [])


def test_the_scope_around_is_tried_when_the_inner_one_has_none() -> None:
    assert choose({"company/acme": ""}, levels=["decision/2", "project/14", ""]) == ("company/acme", [])


def test_several_in_one_level_are_ambiguous_and_sorted() -> None:
    assert choose({"decision/2": "project/7", "decision/1": "project/7"}, levels=["project/7", ""]) == (None, ["decision/1", "decision/2"])


def test_with_no_writer_the_root_comes_first_then_a_single_match_anywhere() -> None:
    assert choose({"company/acme": "", "decision/1": "project/7"}, levels=None) == ("company/acme", [])
    assert choose({"decision/1": "project/7"}, levels=None) == ("decision/1", [])
    assert choose(_TWO_PROJECTS, levels=None) == (None, ["decision/1", "decision/2"])


def test_a_name_outside_every_level_binds_only_when_it_is_the_only_one() -> None:
    assert choose({"decision/1": "project/7"}, levels=["project/14", ""]) == ("decision/1", [])
    assert choose(_TWO_PROJECTS, levels=["project/99", ""]) == (None, ["decision/1", "decision/2"])


def test_nothing_answering_binds_nothing() -> None:
    assert choose({}, levels=[""]) == (None, [])
