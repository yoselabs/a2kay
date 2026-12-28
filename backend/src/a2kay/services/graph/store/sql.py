from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING

from sqlite_sidecar import to_text

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

MAX_CONTAINMENT_DEPTH = 8


def where_sql(clauses: Sequence[str]) -> str:
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


JSON_LIST = "(SELECT value FROM json_each(?))"


def as_json(values: Iterable[str]) -> str:
    return json.dumps(list(values))


def bound(value: object) -> object:
    return to_text(value) if isinstance(value, datetime) else value


def folded(text: str) -> str:
    return text.lower()
