"""The model-output contract before any conversation can be changed."""

from __future__ import annotations

import pytest

from a2kay.bootstrap.jobs.write_call_minutes import _draft
from a2kay.core.typed_errors import InvalidArgumentError

_EMPTY = "## Summary\nA harbor call.\n\n## Decisions & agreements\n_(none)_\n\n## Action items\n_(none)_\n\n## Key facts\n_(none)_\n"


@pytest.mark.parametrize(
    "text",
    [
        "Not minutes.",
        _EMPTY.replace("## Action items\n_(none)_", "## Action items"),
        _EMPTY + "\n## Action items\n- [ ] (me) Send the tide report\n",
        "```markdown\n" + _EMPTY + "```\n",
        _EMPTY.replace("## Action items", "### Action items"),
        _EMPTY.replace("A harbor call.", "See [[Missing harbor]]."),
        _EMPTY.replace("A harbor call.", "See [the plan](../missing.md)."),
    ],
)
def test_a_draft_must_have_four_explicit_sections_without_hidden_or_empty_candidates(text: str) -> None:
    with pytest.raises(InvalidArgumentError):
        _draft(text)


def test_no_candidates_is_explicit_and_keeps_a_valid_body() -> None:
    assert _draft(_EMPTY) == _EMPTY
