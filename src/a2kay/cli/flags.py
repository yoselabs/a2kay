"""Decode the parsed flags of a verb: the one place a CLI value becomes a Python value.

The shelf's ``verb-cli`` reads every non-scalar flag as JSON. A flag whose type is a union with
a string (``--type observation``, ``--rows compact``, ``--body-file /path``) is the same flag an
agent types as a bare word, so a value that does not parse as JSON is taken as the string. A
value that does parse (``["a","b"]``, ``42``) is read as before.
"""

from __future__ import annotations

import json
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


def ref_flag_first(words: list[str], specs: list[FlagSpec]) -> list[str]:
    """``words`` (a verb's arguments) with a leading bare word named ``--ref``, for a verb that takes one.

    ``a2kay read observation/x`` is ``a2kay read --ref observation/x``; ``--ref`` still works.
    """
    takes_ref = any(spec.flag == "--ref" for spec in specs)
    if takes_ref and words and not words[0].startswith("-"):
        return ["--ref", *words]
    return words
