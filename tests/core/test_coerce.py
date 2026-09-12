"""Reading a frontmatter value never raises — a malformed one is dropped.

Frontmatter is user-authored YAML: a field can hold anything, including nothing.
Every reader in a2kay walks the whole vault, so a value it cannot use must produce
a miss for that one field and never an exception, which would take the walk — and
every other file in it — down with it.
"""

from __future__ import annotations

import datetime as _dt

import pytest

from a2kay.core.coerce import opt_str, str_seq


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Robin Vale", "Robin Vale"),
        (" padded ", " padded "),  # not stripped: the author's spacing is theirs
        (None, None),
        ("", None),
        (0, "0"),  # a falsy value that is genuinely present
        (False, "False"),
        (_dt.date(2026, 9, 12), "2026-09-12"),
        ([1, 2], "[1, 2]"),  # nonsense in, a string out — never an exception
    ],
)
def test_opt_str_absent_is_none_everything_else_is_text(value: object, expected: str | None) -> None:
    assert opt_str(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (["a", "b"], ("a", "b")),
        (("a", "b"), ("a", "b")),
        ([], ()),
        (None, ()),
        ("solo", ()),  # a bare scalar is not a one-item sequence here
        (["a", "", None, "b"], ("a", "b")),  # holes an author left behind
        ([1, 2], ("1", "2")),
        ({"a": 1}, ()),  # a mapping where a list belongs is a miss, not a crash
    ],
)
def test_str_seq_keeps_the_usable_items_and_drops_the_rest(value: object, expected: tuple[str, ...]) -> None:
    assert str_seq(value) == expected


def test_neither_raises_on_an_object_that_explodes_when_stringified() -> None:
    """The policy is total. A `__str__` that raises is still the field's problem, not the walk's."""

    class Hostile:
        def __str__(self) -> str:
            msg = "boom"
            raise RuntimeError(msg)

    assert opt_str(Hostile()) is None
    assert str_seq([Hostile(), "kept"]) == ("kept",)


@pytest.mark.parametrize("value", [[], {}, ""])
def test_an_empty_container_reads_as_absent_too(value: object) -> None:
    """The absence rule is `lean_wire.is_empty`, shared with the shelf's write side.
    An author who left `aliases:` with nothing under it wrote nothing, and the local
    rule used to disagree — `opt_str({})` returned the string `"{}"`."""
    assert opt_str(value) is None
