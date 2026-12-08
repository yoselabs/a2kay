"""Fragments of SQL and the bound values the store's reads and writes share."""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING

from sqlite_sidecar import to_text

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

#: Depth bound for the transitive ``contained_in`` descent (graph-index D-D): real
#: containment is shallow (project → stage → register → item = 3); this is a safety
#: cap against a pathological/cyclic edge set, not a real limit.
MAX_CONTAINMENT_DEPTH = 8


def where_sql(clauses: Sequence[str]) -> str:
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


#: ``x IN`` a list bound as ONE JSON-array parameter: no placeholder per value, so no
#: ceiling on how many (SQLite allows 32,766 variables; a full index unbinds more keys).
JSON_LIST = "(SELECT value FROM json_each(?))"


def as_json(values: Iterable[str]) -> str:
    return json.dumps(list(values))


def bound(value: object) -> object:
    """A bound value as the file holds it: a ``datetime`` is fixed-width ISO text."""
    return to_text(value) if isinstance(value, datetime) else value


def folded(text: str) -> str:
    """The case-folded spelling ``node_key.fold`` holds and the name tier compares."""
    return text.lower()
