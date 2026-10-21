"""``forgive``: the spellings an agent takes from a tool call, as the flags they stand for (``a2kay.cli.flags``)."""

from __future__ import annotations

from typing import Annotated, Any

import pytest
from pydantic import Field
from verb_cli import flags_of

from a2kay.cli.flags import forgive


async def _find(
    *,
    text: str | list[str] | None = None,
    type_: Annotated[str | list[str] | None, Field(alias="type")] = None,
    order: str | None = None,
    limit: int | None = None,
    candidates: bool = True,
) -> Any: ...


async def _read(*, ref: str, digest: bool = False) -> Any: ...


async def _intro(*, kind: str | list[str] | None = None, omit_base: bool = False) -> Any: ...


async def _feedback(*, friction: str, kind: str = "ux") -> Any: ...


_FIND, _READ, _INTRO, _FEEDBACK = (flags_of(fn) for fn in (_find, _read, _intro, _feedback))

_CASES: list[tuple[str, list[Any], list[str], list[str]]] = [
    ("name=value", _FIND, ["order=-when", "limit=20"], ["--order=-when", "--limit=20"]),
    ("a flag value that starts with a dash", _FIND, ["--order", "-when"], ["--order=-when"]),
    ("a comma list", _FIND, ["--type", "a,b"], ['--type=["a", "b"]']),
    ("a comma list, spaced; text keeps its comma", _FIND, ["type=a, b", "--text", "x, y"], ['--type=["a", "b"]', "--text=x, y"]),
    ("a JSON list is left as JSON", _FIND, ['--type=["a,b"]'], ['--type=["a,b"]']),
    ("a flag's value is not a name=value", _FIND, ["--text", "type=a"], ["--text=type=a"]),
    ("a bare word is the text", _FIND, ["words"], ["--text=words"]),
    ("a bare word beside a flag", _FIND, ["words", "limit=3"], ["--limit=3", "--text=words"]),
    ("two bare words are left to the parser", _FIND, ["a", "b"], ["a", "b"]),
    ("a bare word beside --text is left to the parser", _FIND, ["--text=x", "y"], ["--text=x", "y"]),
    ("--flag=false", _FIND, ["--candidates=false"], ["--no-candidates"]),
    ("flag=false", _FIND, ["candidates=false"], ["--no-candidates"]),
    ("flag=true", _FIND, ["candidates=true"], ["--candidates"]),
    ("a switch given a non-truth is left to the parser", _FIND, ["--candidates=maybe"], ["--candidates=maybe"]),
    ("--no-flag", _FIND, ["--no-candidates"], ["--no-candidates"]),
    ("an unknown name=value is a bare word", _FIND, ["nosuch=1"], ["--text=nosuch=1"]),
    ("a bare ref, a switch", _READ, ["project/7", "--digest"], ["--digest", "--ref=project/7"]),
    ("ref=, digest=true", _READ, ["ref=project/7", "digest=true"], ["--ref=project/7", "--digest"]),
    ("a bare kind", _INTRO, ["decision"], ["--kind=decision"]),
    ("a bare kind list", _INTRO, ["decision,option"], ['--kind=["decision", "option"]']),
    ("a hyphenated name", _INTRO, ["kind=decision", "omit-base=true"], ["--kind=decision", "--omit-base"]),
    ("a verb with a required flag takes no bare word", _FEEDBACK, ["slow"], ["slow"]),
]


@pytest.mark.parametrize(("specs", "words", "flags"), [c[1:] for c in _CASES], ids=[c[0] for c in _CASES])
def test_a_spelling_from_a_tool_call_becomes_the_flag_it_stands_for(specs: list[Any], words: list[str], flags: list[str]) -> None:
    assert forgive(words, specs) == flags
