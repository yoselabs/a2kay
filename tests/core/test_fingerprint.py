"""What makes two creates the same create (ADR 0090: identical = same canonical content)."""

from __future__ import annotations

from typing import Any

import pytest

from a2kay.core.fingerprint import create_fingerprint


def _fp(
    fields: dict[str, Any] | None = None,
    *,
    parent: str | None = "project/7",
    body: str | None = "Notes.\n",
    attachments: tuple[str, ...] = (),
) -> str:
    return create_fingerprint("observation", parent, fields or {}, body, attachments)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        pytest.param(_fp({"tags": ["a", "b"]}), _fp({"tags": ["b", "a"]}), id="list order"),
        pytest.param(_fp({"n": [{"k": 1}, {"k": 2}]}), _fp({"n": [{"k": 2}, {"k": 1}]}), id="list of mappings, order"),
        pytest.param(_fp({"id": "1", "created": "2026-01-01"}), _fp({"id": "2", "created": "2026-02-02"}), id="id and dates"),
        pytest.param(_fp(body="Notes.\r\n"), _fp(body="Notes."), id="line ends and trailing blanks"),
        pytest.param(_fp(attachments=("aa", "bb")), _fp(attachments=("bb", "aa")), id="attachments by hash, any order"),
        pytest.param(_fp({"x": None}), _fp(), id="a null field is absent"),
    ],
)
def test_creates_that_differ_only_in_what_is_not_content_are_the_same(one: str, other: str) -> None:
    assert one == other


@pytest.mark.parametrize(
    ("one", "other"),
    [
        pytest.param(_fp(parent="project/7"), _fp(parent="project/8"), id="the parent counts"),
        pytest.param(_fp({"tags": ["a"]}), _fp({"tags": ["a", "a"]}), id="a repeated member is content"),
        pytest.param(_fp(body="One."), _fp(body="Two."), id="body"),
        pytest.param(_fp(attachments=("aa",)), _fp(attachments=("bb",)), id="attachment bytes"),
        pytest.param(_fp({"tags": ["a"]}), _fp({"labels": ["a"]}), id="field name"),
    ],
)
def test_creates_that_differ_in_content_are_not(one: str, other: str) -> None:
    assert one != other
