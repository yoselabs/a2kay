"""``core/calls/transcript.py``: a transcript's name, the text it accepts, the bytes it is kept as."""

from __future__ import annotations

import pytest

from a2kay.core.calls import transcript
from a2kay.core.typed_errors import InvalidArgumentError


@pytest.mark.parametrize(("text", "kept"), [("[09:00:01] a: hi", "[09:00:01] a: hi\n"), ("[09:00:01] a: hi\n\n", "[09:00:01] a: hi\n")])
def test_a_transcript_is_kept_ending_in_one_newline(text: str, kept: str) -> None:
    assert transcript.stored(text).decode() == kept


@pytest.mark.parametrize(("value", "kept"), [(None, None), ("", None), ("[09:00:01] a: hi", "[09:00:01] a: hi")])
def test_absent_text_is_none_and_other_text_is_kept(value: str | None, kept: str | None) -> None:
    assert transcript.text_of(value, argument="transcript") == kept


def test_text_of_only_blanks_is_refused_naming_the_argument() -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        transcript.text_of(" \n ", argument="append_transcript")
    assert refused.value.details["argument"] == "append_transcript"


def test_the_transcript_is_named_after_the_conversation() -> None:
    assert transcript.name_of("2026-10-08_09-00-00Z") == "2026-10-08_09-00-00Z.transcript.md"
