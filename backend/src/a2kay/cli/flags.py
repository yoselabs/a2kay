"""What a2kay refuses at the command line that the shelf's parse lets through.

The shelf's CLI (`verbs`, `verb-cli`) reads the flags, forgives an agent's spellings (:data:`LENIENT`) and calls the verb. An
argument typed as an object (``where``, ``fields``, ``add``…) that is given a number or a list is a typed refusal here, with an
example of the call, not the traceback the verb would raise on a value it cannot index (a2kay-6x01).
"""

from __future__ import annotations

import types
import typing
from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

from verb_cli import Lenient

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from verb_cli import FlagSpec


def _refuse_word(spec: FlagSpec, text: str) -> Exception | None:
    """A word that is not JSON for an object-typed flag: the typed refusal with its example, else the shelf's own."""
    try:
        _refuse_non_object(spec, text)
    except InvalidArgumentError as refusal:
        return refusal
    return None


#: A lone bare word is the verb's `--ref`, else its `--text`; the commas of `text` and `kinds` are text, not a list.
LENIENT = Lenient(first=("--ref", "--text"), literal=("text", "kinds"), refuse=_refuse_word)


def refuse_non_object(specs: list[FlagSpec], kwargs: Mapping[str, object]) -> None:
    """A typed refusal for an object-typed flag in ``kwargs`` that is not an object (or a list of them)."""
    for spec in specs:
        if spec.dest in kwargs and spec.needs_json:
            _refuse_non_object(spec, kwargs[spec.dest])


#: What an object-typed argument takes, as an example of the call, where one reads better than the generic.
_EXAMPLES = {"where": '{"contained_in": "project/x"}'}


def _is_object_type(base: object) -> bool:
    """Whether ``base`` is a mapping (``dict[str, object]``), alone or optional — no member for a plain value."""
    members = typing.get_args(base) if isinstance(base, types.UnionType) or typing.get_origin(base) is typing.Union else (base,)
    members = tuple(m for m in members if m is not type(None))
    return bool(members) and all(_origin(m) in (dict, Mapping) for m in members)


def _is_object_list(base: object) -> bool:
    """Whether ``base`` is a list of mappings (``list[dict[str, object]]``)."""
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
        if isinstance(value, list) and all(isinstance(v, dict) for v in cast("list[object]", value)):
            return
        wants, example = "a list of objects", '[{"<field>": <value>}]'
    else:
        return
    msg = f"invalid_argument: {name} takes {wants}, not {value!r}"
    hint = f"write {name}={example}"
    if name == "where" and isinstance(value, str):
        hint += f'; to list what is under a parent, write parent={value} (or where={{"contained_in": "{value}"}})'
    raise InvalidArgumentError(msg, hint=hint, details={"argument": name, "value": value})


def _origin(member: object) -> object:
    """``dict`` for ``dict[str, object]``; the member itself when it is not parametrized."""
    origin = typing.get_origin(member)
    return member if origin is None else origin
