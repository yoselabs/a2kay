"""``forgive``: the spellings an agent takes from a tool call, as the flags they stand for (``a2kay.cli.flags``)."""

from __future__ import annotations

from typing import Annotated, Any

import pytest
from pydantic import Field
from verb_cli import flags_of

from a2kay.cli.flags import describe_model_flags, forgive
from a2kay.cli.verbs import parse_verb
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.wire.models import Sensitive  # noqa: TC001 — flags_of resolves the annotation at run time


async def _find(
    *,
    text: str | list[str] | None = None,
    type_: Annotated[str | list[str] | None, Field(alias="type")] = None,
    order: str | None = None,
    limit: int | None = None,
    candidates: bool = True,
) -> Any: ...


async def _read(*, ref: str, digest: bool = False) -> Any: ...


async def _intro(*, kinds: list[str] | None = None, purpose: str | None = None) -> Any: ...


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
    ("a bare word is not coerced to kinds", _INTRO, ["decision"], ["decision"]),
    ("a comma list is not coerced to kinds", _INTRO, ["decision,option"], ["decision,option"]),
    ("an explicit purpose", _INTRO, ['kinds=["decision"]', "purpose=write"], ['--kinds=["decision"]', "--purpose=write"]),
    ("a verb with a required flag takes no bare word", _FEEDBACK, ["slow"], ["slow"]),
]


@pytest.mark.parametrize(("specs", "words", "flags"), [c[1:] for c in _CASES], ids=[c[0] for c in _CASES])
def test_a_spelling_from_a_tool_call_becomes_the_flag_it_stands_for(specs: list[Any], words: list[str], flags: list[str]) -> None:
    assert forgive(words, specs) == flags


# Every verb argument typed as an object, and the one typed as a list of objects: (command words, the argument refused).
_OBJECT_ARGUMENTS: list[tuple[list[str], str]] = [
    (["find", "where=project/x"], "where"),
    (["entity", "create", "--title", "T", "--type", "project", "fields=project/x"], "fields"),
    (["entity", "create", "items=project/x"], "items"),
    (["entity", "update", "--ref", "project/x", "--version", "v", "fields=oops"], "fields"),
    (["entity", "update", "--ref", "project/x", "--version", "v", "add=oops"], "add"),
    (["entity", "update", "--ref", "project/x", "--version", "v", "remove=oops"], "remove"),
    (["entity", "write_distilled", "--ref", "project/x", "--body", "b", "fields=oops"], "fields"),
    (["ontology", "register", "definition=oops"], "definition"),
    (["ontology", "update", "--type", "project", "patch=oops"], "patch"),
    (["ontology", "validate_type", "--type", "project", "frontmatter=oops"], "frontmatter"),
    (["admin", "profile_set", "--body", "b", "frontmatter=oops"], "frontmatter"),
    (["admin", "run_job", "--name", "j", "args=oops"], "args"),
    (["find", "where=42"], "where"),
    (["find", 'where=["a"]'], "where"),
]


@pytest.mark.parametrize(("words", "argument"), _OBJECT_ARGUMENTS, ids=[" ".join(w) for w, _ in _OBJECT_ARGUMENTS])
def test_a_non_object_for_an_object_argument_is_a_typed_refusal(words: list[str], argument: str) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        parse_verb(words)
    assert refused.value.code == "invalid_argument"
    assert refused.value.details["argument"] == argument
    assert "object" in str(refused.value)
    assert refused.value.hint is not None
    assert f"{argument}=" in refused.value.hint


def test_a_ref_for_where_points_at_parent() -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        parse_verb(["find", "where=project/x"])
    assert 'where={"contained_in": "project/x"}' in (refused.value.hint or "")
    assert "parent=" in (refused.value.hint or "")


@pytest.mark.parametrize("word", ["true", "false", "42"])
def test_a_scalar_for_the_model_typed_sensitive_flag_is_a_refusal_naming_its_keys(word: str) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        parse_verb(["read", "--ref", "project/x", "--sensitive", word])
    assert refused.value.details["argument"] == "sensitive"
    assert '{"level": …, "reason": …}' in str(refused.value)
    assert refused.value.hint is not None
    assert "sensitive=" in refused.value.hint


def test_the_help_of_a_model_typed_flag_shows_its_keys() -> None:
    async def _read_sensitive(*, ref: str, sensitive: Sensitive | None = None) -> Any: ...

    helps = {spec.dest: spec.help for spec in describe_model_flags(flags_of(_read_sensitive))}
    assert helps["sensitive"] == 'a JSON object {"level": …, "reason": …}'
    assert helps["ref"] == "text"  # verb-cli's label for a parameter with no description
