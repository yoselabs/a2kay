"""Decode the parsed flags of a verb: the one place a CLI value becomes a Python value.

The shelf's ``verb-cli`` reads every non-scalar flag as JSON. A flag whose type is a union with
a string (``--type observation``, ``--rows compact``, ``--body-file /path``) is the same flag an
agent types as a bare word, so a value that does not parse as JSON is taken as the string. A
value that does parse (``["a","b"]``, ``42``) is read as before. :func:`forgive` rewrites the
spellings an agent takes from a tool call (``name=value``, ``flag=false``, ``--kind a,b``) first.
"""

from __future__ import annotations

import json
import types
import typing
from typing import TYPE_CHECKING, Any

from verb_cli import kwargs_of as _shelf_kwargs_of

if TYPE_CHECKING:
    import argparse

    from verb_cli import FlagSpec


def kwargs_of(ns: argparse.Namespace, specs: list[FlagSpec]) -> dict[str, Any]:
    """The shelf's ``kwargs_of``, with a plain string taken for a JSON flag it does not parse as.

    A model-typed flag (``model_validate``) stays strict: only JSON can be a model.
    """
    for spec in specs:
        value = getattr(ns, spec.dest, None)
        if spec.needs_json and isinstance(value, str) and not hasattr(spec.base, "model_validate") and not _parses(value):
            setattr(ns, spec.dest, json.dumps(value))
    return _shelf_kwargs_of(ns, specs)


def _parses(text: str) -> bool:
    try:
        json.loads(text)
    except json.JSONDecodeError:
        return False
    return True


_TRUE = frozenset({"true", "yes", "on", "1"})
_FALSE = frozenset({"false", "no", "off", "0"})
#: Where a lone bare word goes, on a verb that has no required flag and exactly one of these (a verb with `--ref` takes it there).
_FIRST_ARGUMENT = ("--kind", "--text")


def takes_words(spec: FlagSpec) -> bool:
    """Whether ``spec`` is a flag whose value may be a list of words (``--kind a,b``).

    ``text`` is not: a comma in a question is punctuation, and its list is a deliberate JSON one.
    """
    if spec.dest == "text":
        return False
    base = spec.base
    members = typing.get_args(base) if isinstance(base, types.UnionType) or typing.get_origin(base) is typing.Union else (base,)
    return any(typing.get_origin(m) is list and typing.get_args(m) == (str,) for m in members)


def forgive(words: list[str], specs: list[FlagSpec]) -> list[str]:
    """``words`` (a verb's arguments) rewritten into the flag syntax the parser reads.

    An agent writes what a tool call looks like, so these are all the flags they stand for:
    ``name=value`` for any flag of the verb; ``--flag=false`` and ``flag=false`` for a switch;
    ``--kind a,b`` for a flag that takes a list of words; one bare word as the verb's first
    argument (``--ref`` where it has one; else ``--kind`` or ``--text``, if the verb has exactly
    one of them and no required flag, so it is unambiguous). Each flag is written ``--flag=value``,
    so a value that starts with ``-`` (``order=-when``) is not read as a flag.
    """
    by_flag = {spec.flag: spec for spec in specs}
    by_name = {spec.flag.removeprefix("--").replace("-", "_"): spec for spec in specs}
    out: list[str] = []
    bare: list[str] = []
    seen: set[str] = set()
    rest = iter(words)
    for word in rest:
        if word.startswith("-"):
            head, eq, value = word.partition("=")
            spec = by_flag.get(head)
            if spec is None:
                negated = by_flag.get("--" + head.removeprefix("--no-")) if head.startswith("--no-") else None
                seen.update({negated.flag} if negated is not None else ())
                out.append(word)
            elif _is_switch(spec):
                seen.add(spec.flag)
                out.append(_switch(spec, value, word) if eq else word)
            else:
                seen.add(spec.flag)
                out.append(_flag(spec, value if eq else next(rest, None)))
            continue
        name, eq, value = word.partition("=")
        spec = by_name.get(name.replace("-", "_")) if eq else None
        if spec is None:
            bare.append(word)
        elif _is_switch(spec):
            seen.add(spec.flag)
            out.append(_switch(spec, value, spec.flag))
        else:
            seen.add(spec.flag)
            out.append(_flag(spec, value))
    first = _first_argument(specs)
    if len(bare) == 1 and first is not None and first.flag not in seen:
        return [*out, _flag(first, bare[0])]
    return [*out, *bare]


def _is_switch(spec: FlagSpec) -> bool:
    return spec.base is bool and not spec.needs_json


def _switch(spec: FlagSpec, value: str, word: str) -> str:
    """``--flag`` or ``--no-flag`` for a spelled-out truth; ``word`` as it was when it is neither."""
    spelled = value.strip().lower()
    if spelled in _TRUE:
        return spec.flag
    if spelled in _FALSE:
        return "--no-" + spec.flag.removeprefix("--")
    return word


def _flag(spec: FlagSpec, value: str | None) -> str:
    """``--flag=value``; a list of words is written as the JSON list the flag reads."""
    if value is None:
        return spec.flag  # a flag with no value: the parser says so
    if takes_words(spec) and "," in value and not value.lstrip().startswith(("[", '"', "{")):
        value = json.dumps([part.strip() for part in value.split(",") if part.strip()])
    return f"{spec.flag}={value}"


def _first_argument(specs: list[FlagSpec]) -> FlagSpec | None:
    by_flag = {spec.flag: spec for spec in specs}
    if "--ref" in by_flag:
        return by_flag["--ref"]
    if any(spec.required for spec in specs):
        return None
    named = [by_flag[flag] for flag in _FIRST_ARGUMENT if flag in by_flag]
    return named[0] if len(named) == 1 else None
