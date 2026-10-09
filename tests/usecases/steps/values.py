"""Reading and comparing the values a step sees (STEPS.md "Paths", "Comparing", "`matches:`")."""

from __future__ import annotations

import json
import re
from typing import Any

#: A key absent from a value, apart from a key present with `null`.
MISSING: Any = object()


def dig(value: Any, path: str) -> Any:
    """The value at a dotted `path`: a number indexes a list (`-1` the last), `*` maps over one."""
    if not path or value is MISSING:
        return value
    head, _, rest = path.partition(".")
    if head == "*":
        assert isinstance(value, list), f"* on a {type(value).__name__}: {value!r}"
        return [dig(item, rest) for item in value]
    return dig(_step(value, head), rest)


def _step(value: Any, key: str) -> Any:
    if isinstance(value, list) and re.fullmatch(r"-?\d+", key):
        index = int(key)
        return value[index] if -len(value) <= index < len(value) else MISSING
    if isinstance(value, dict):
        return value.get(key, MISSING)
    return MISSING


def as_text(value: Any) -> str:
    """A string as is, a list as its items' text joined by `, `, anything else as JSON."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ", ".join(as_text(item) for item in value)
    return json.dumps(value)


def compare(actual: Any, op: str, expected: str) -> bool:
    """`actual {op} expected`, for every `{op}` STEPS.md lists."""
    if op in {"contains", "does not contain"}:
        found = any(expected in as_text(item) for item in actual) if isinstance(actual, list) else expected in as_text(actual)
        return found == (op == "contains")
    text = as_text(actual)
    checks = {
        "is": lambda: text == expected,
        "is not": lambda: text != expected,
        "starts with": lambda: text.startswith(expected),
        "ends with": lambda: text.endswith(expected),
        "is more than": lambda: float(text) > float(expected),
    }
    return checks[op]()


def matches(expected: Any, actual: Any) -> bool:
    """Subset match: named keys only, objects recursively, a list of objects item by item
    against any actual item, a list of plain values as the same values in any order."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and matches(v, actual[k]) for k, v in expected.items())
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return False
        if all(isinstance(item, dict) for item in expected):
            return all(any(matches(e, a) for a in actual) for e in expected)
        return sorted(map(json.dumps, expected)) == sorted(map(json.dumps, actual))
    return bool(expected == actual)
