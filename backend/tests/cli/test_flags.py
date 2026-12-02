"""What a2kay refuses at the command line beyond the shelf's parse, and the spellings it forgives (``a2kay.cli.flags``)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from a2kay.cli.verbs import parse_verb
from a2kay.core.typed_errors import InvalidArgumentError


@pytest.mark.parametrize(
    ("words", "route", "argument"),
    [
        (["read", "project/7"], ("entity", "read"), "ref"),
        (["ref=project/7", "outline=true"], ("entity", "read"), "ref"),
        (["find", "tide"], ("graph", "query"), "text"),
        (["find", "text=tide", "limit=3"], ("graph", "query"), "limit"),
    ],
)
def test_a_spelling_from_a_tool_call_runs_the_verb_it_stands_for(words: list[str], route: tuple[str, str], argument: str) -> None:
    found, kwargs = parse_verb(words if words[0] in {"read", "find"} else ["read", *words])
    assert found == route
    assert argument in kwargs


# Every verb argument typed as an object, and the one typed as a list of objects: (command words, the argument refused).
_OBJECT_ARGUMENTS: list[tuple[list[str], str]] = [
    (["find", "where=42"], "where"),
    (["entity", "create", "--title", "T", "--type", "project", "fields=42"], "fields"),
    (["entity", "create", "items=42"], "items"),
    (["entity", "update", "--ref", "project/x", "--version", "v", "fields=42"], "fields"),
    (["entity", "update", "--ref", "project/x", "--version", "v", "add=42"], "add"),
    (["entity", "update", "--ref", "project/x", "--version", "v", "remove=42"], "remove"),
    (["entity", "write_distilled", "--ref", "project/x", "--body", "b", "fields=42"], "fields"),
    (["ontology", "register", "definition=42"], "definition"),
    (["ontology", "update", "--type", "project", "patch=42"], "patch"),
    (["ontology", "validate_type", "--type", "project", "frontmatter=42"], "frontmatter"),
    (["admin", "profile_set", "--body", "b", "frontmatter=42"], "frontmatter"),
    (["admin", "run_job", "--name", "j", "args=42"], "args"),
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


def test_a_word_for_an_object_argument_is_the_typed_refusal_with_its_example() -> None:
    with pytest.raises(InvalidArgumentError, match="where takes an object") as refused:
        parse_verb(["find", "where=project/x"])
    assert "parent=project/x" in (refused.value.hint or "")


@pytest.mark.parametrize("word", ["true", "false", "42"])
def test_a_scalar_for_the_model_typed_sensitive_flag_is_refused_by_its_model(word: str) -> None:
    with pytest.raises(ValidationError, match="Sensitive"):
        parse_verb(["read", "--ref", "project/x", "--sensitive", word])
