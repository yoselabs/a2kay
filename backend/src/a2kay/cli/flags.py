"""Decode the parsed flags of a verb: the one place a CLI value becomes a Python value.

The shelf's ``verb-cli`` reads every non-scalar flag as JSON. A flag whose type is a union with
a string (``--type observation``, ``--rows compact``, ``--body-file /path``) is the same flag an
agent types as a bare word, so a value that does not parse as JSON is taken as the string. A
value that does parse (``["a","b"]``, ``42``) is read as before. :func:`forgive` rewrites the
spellings an agent takes from a tool call (``name=value``, ``flag=false``, ``--type a,b``) first.
"""

from __future__ import annotations

import json
import types
import typing
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ValidationError
from verb_cli import kwargs_of as _shelf_kwargs_of

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    import argparse

    from verb_cli import FlagSpec


def kwargs_of(ns: argparse.Namespace, specs: list[FlagSpec]) -> dict[str, Any]:
    """The shelf's ``kwargs_of``, with a plain string taken for a JSON flag it does not parse as.

    A model-typed flag (``model_validate``) stays strict: only JSON can be a model. So does an
    object-typed one (``where``, ``fields``, ``add``…): a word, a number or a list for it is a typed
    refusal here, not the traceback the verb would raise on a value it cannot index.
    """
    for spec in specs:
        value = getattr(ns, spec.dest, None)
        if spec.needs_json and isinstance(value, str) and not hasattr(spec.base, "model_validate") and not _parses(value):
            setattr(ns, spec.dest, json.dumps(value))
    try:
        kwargs = _shelf_kwargs_of(ns, specs)
    except ValidationError as exc:
        raise _model_refusal(ns, specs, exc) from exc
    for spec in specs:
        if spec.dest in kwargs and spec.needs_json:
            _refuse_non_object(spec, kwargs[spec.dest])
    return kwargs


def _model_of(base: Any) -> type[BaseModel] | None:
    """The pydantic model a flag's type is, alone or optional; ``None`` for any other type."""
    members = typing.get_args(base) if isinstance(base, types.UnionType) or typing.get_origin(base) is typing.Union else (base,)
    found = [m for m in members if isinstance(m, type) and issubclass(m, BaseModel)]
    return found[0] if len(found) == 1 else None


def _shape(model: type[BaseModel]) -> str:
    """``{"level": …, "reason": …}``: the keys a model-typed flag takes, so help and a refusal can show them."""
    return "{" + ", ".join(f'"{name}": …' for name in model.model_fields) + "}"


# verb-cli 0.2.0 gives a parameter with no description a type label as its help; for a model it is this.
_MODEL_LABEL = "JSON object"


def describe_model_flags(specs: list[FlagSpec]) -> list[FlagSpec]:
    """``specs`` where a model-typed flag with no help of its own (none, or verb-cli's generic type label) says it takes
    a JSON object and which keys (``--sensitive`` is ``{"level": …, "reason": …}``, not ``true``; a2kay-6x01.31)."""
    out: list[FlagSpec] = []
    for spec in specs:
        model = _model_of(spec.base)
        bare = model is not None and spec.help in {None, _MODEL_LABEL}
        out.append(replace(spec, help=f"a JSON object {_shape(model)}") if bare and model is not None else spec)
    return out


def _model_refusal(ns: argparse.Namespace, specs: list[FlagSpec], exc: ValidationError) -> InvalidArgumentError:
    """A model-typed flag's value the model refused, as a typed refusal naming the keys the flag takes."""
    for spec in specs:
        model = _model_of(spec.base)
        value = getattr(ns, spec.dest, None)
        if model is None or value is None:
            continue
        try:
            model.model_validate(json.loads(value) if isinstance(value, str) else value)
        except (ValidationError, json.JSONDecodeError):
            shape = _shape(model)
            reason = exc.errors()[0]["msg"]
            msg = f"invalid_argument: {spec.dest} takes a JSON object {shape}, not {value!r}: {reason}"
            return InvalidArgumentError(msg, hint=f"write {spec.dest}={shape}", details={"argument": spec.dest, "value": value})
    return InvalidArgumentError(f"invalid_argument: {exc.errors()[0]['msg']}", details={"argument": "unknown"})


#: What an object-typed argument takes, as an example of the call, where one reads better than the generic.
_EXAMPLES = {"where": '{"contained_in": "project/x"}'}


def _is_object_type(base: Any) -> bool:
    """Whether ``base`` is a mapping (``dict[str, Any]``), alone or optional — no member for a plain value."""
    members = typing.get_args(base) if isinstance(base, types.UnionType) or typing.get_origin(base) is typing.Union else (base,)
    members = tuple(m for m in members if m is not type(None))
    return bool(members) and all(_origin(m) in (dict, Mapping) for m in members)


def _is_object_list(base: Any) -> bool:
    """Whether ``base`` is a list of mappings (``list[dict[str, Any]]``)."""
    args = typing.get_args(base)
    return typing.get_origin(base) is list and len(args) == 1 and _is_object_type(args[0])


def _refuse_non_object(spec: FlagSpec, value: object) -> None:
    """``value`` for an object-typed (or list-of-objects) argument must be one; anything else is refused with an example."""
    name = spec.dest
    if value is None:
        return
    if _is_object_type(spec.base):
        if isinstance(value, dict):
            return
        wants, example = "an object of field → value", _EXAMPLES.get(name, '{"<field>": <value>}')
    elif _is_object_list(spec.base):
        if isinstance(value, list) and all(isinstance(v, dict) for v in value):
            return
        wants, example = "a list of objects", '[{"<field>": <value>}]'
    else:
        return
    msg = f"invalid_argument: {name} takes {wants}, not {value!r}"
    hint = f"write {name}={example}"
    if name == "where" and isinstance(value, str):
        hint += f'; to list what is under a parent, write parent={value} (or where={{"contained_in": "{value}"}})'
    raise InvalidArgumentError(msg, hint=hint, details={"argument": name, "value": value})


def _parses(text: str) -> bool:
    try:
        json.loads(text)
    except json.JSONDecodeError:
        return False
    return True


_TRUE = frozenset({"true", "yes", "on", "1"})
_FALSE = frozenset({"false", "no", "off", "0"})
#: Where a lone bare word goes, on a verb that has no required flag and exactly one of these (a verb with `--ref` takes it there).
_FIRST_ARGUMENT = ("--text",)


def takes_words(spec: FlagSpec) -> bool:
    """Whether ``spec`` is a flag whose value may be a list of words (``--type a,b``).

    ``text`` and ``kinds`` require deliberate JSON arrays; a comma in a question is punctuation.
    """
    if spec.dest in {"text", "kinds"}:
        return False
    base = spec.base
    members = typing.get_args(base) if isinstance(base, types.UnionType) or typing.get_origin(base) is typing.Union else (base,)
    return any(typing.get_origin(m) is list and typing.get_args(m) == (str,) for m in members)


def forgive(words: list[str], specs: list[FlagSpec]) -> list[str]:
    """``words`` (a verb's arguments) rewritten into the flag syntax the parser reads.

    An agent writes what a tool call looks like, so these are all the flags they stand for:
    ``name=value`` for any flag of the verb; ``--flag=false`` and ``flag=false`` for a switch;
    ``--type a,b`` for a flag that takes a list of words; one bare word as the verb's first
    argument (``--ref`` where it has one; else ``--text``, if the verb has exactly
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


def _origin(member: Any) -> Any:
    """``dict`` for ``dict[str, Any]``; the member itself when it is not parametrized."""
    origin: Any = typing.get_origin(member)
    return member if origin is None else origin
