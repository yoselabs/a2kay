"""The vault format record: what is written, read and refused (ADR 0051)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import VaultFormatError
from a2kay.core.vault.vault_format import (
    VAULT_FORMAT,
    format_path,
    format_problem,
    parse_format,
    read_format,
    require_format,
    write_format,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("format: 3\n", 3),
        ("format: '3'\n", None),
        ("format: true\n", None),
        ("format: 2.5\n", None),
        ("other: 1\n", None),
        ("- 1\n", None),
        ("", None),
        ("{unclosed", None),
    ],
)
def test_parse_format_takes_an_integer_and_nothing_else(text: str, expected: int | None) -> None:
    assert parse_format(text) == expected


def test_a_record_round_trips_and_a_missing_one_reads_as_none(tmp_path: Path) -> None:
    assert read_format(tmp_path) is None
    write_format(tmp_path)
    assert format_path(tmp_path).read_text(encoding="utf-8") == f"format: {VAULT_FORMAT}\n"
    assert read_format(tmp_path) == VAULT_FORMAT
    write_format(tmp_path, 7)
    assert read_format(tmp_path) == 7


@pytest.mark.parametrize(
    ("recorded", "says"),
    [
        (VAULT_FORMAT, None),
        (None, "run `a2kay migrate`"),
        (VAULT_FORMAT - 1, "run `a2kay migrate`"),
        (
            VAULT_FORMAT + 1,
            f"in format {VAULT_FORMAT + 1}, written by a newer a2kay; this a2kay reads up to {VAULT_FORMAT} - update a2kay and restart",
        ),
    ],
)
def test_format_problem_names_what_to_do(recorded: int | None, says: str | None) -> None:
    problem = format_problem(recorded)
    assert (problem is None) if says is None else (problem is not None and says in problem)


def test_require_format_raises_with_both_numbers(tmp_path: Path) -> None:
    write_format(tmp_path, VAULT_FORMAT + 1)
    with pytest.raises(VaultFormatError) as exc:
        require_format(tmp_path)
    assert exc.value.details == {"vault": str(tmp_path), "vault_format": VAULT_FORMAT + 1, "code_format": VAULT_FORMAT}
    write_format(tmp_path)
    require_format(tmp_path)
