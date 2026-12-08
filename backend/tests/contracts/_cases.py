"""The question set and probes from `tests/coldvault/questions.yml`, as pytest params.

`CAPABILITIES` is the ratchet: the `needs` tags that have landed. A case needing a tag
not in it is `xfail(strict=True)`, so the change that makes it pass must add its tag
here — and a regression on a passing case is a plain failure. It lives here, not in
`conftest.py`, because parametrization needs it at collection time.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from tests._helpers import as_list, as_map, maps
from tests.contracts._ask import Call

_QUESTIONS = Path(__file__).parent.parent / "coldvault" / "questions.yml"

#: Tags already landed. `participant-edges`: a `[[person/N]]` in a call's `participants`
#: (a plain `list[string]` field) is already a `references` edge
#: (`graph.indexer._index_edges_for`). The review's miss there was data — attendees left
#: in `extra` (C13) — which the migration owns, not the server. `exact-search` and
#: `entity-hits`: search-matches (ids/dates/phrases match whole, one hit per entity).
#: `read-budget`: a read over 12 KB (the whole response) is lead + outline, `section=` reads one part,
#: and children are counted rather than listed (05-read-granularity §4.1-4.2).
#: `defaults-visible`: a read shows a kind default the file leaves out, marked (04 §4.4).
#: `aliases`: an addressing argument takes a name one entity answers to (mcp-wire-v2 D4).
#: `recency`: intro shows the latest entities by domain time, not by a stamp (D7).
#: `sensitivity`: private and restricted entities are left out of every answer unless the
#: call opts in, and restricted asks the owner (entity-sensitivity).
CAPABILITIES: frozenset[str] = frozenset(
    {"participant-edges", "exact-search", "entity-hits", "read-budget", "defaults-visible", "aliases", "recency", "sensitivity"}
)


@dataclass(frozen=True)
class Question:
    id: str
    review: str
    ask: str
    call: Call
    expect: dict[str, object]
    max_bytes: int
    needs: frozenset[str]


@dataclass(frozen=True)
class Probe:
    id: str
    call: Call
    expect: str
    refs: list[str]
    needs: frozenset[str]


def _load() -> dict[str, object]:
    return as_map(YAML(typ="safe").load(_QUESTIONS.read_text(encoding="utf-8")))


def _call(raw: object) -> Call:
    call = as_map(raw)
    return Call(tool=str(call["tool"]), args=as_map(call.get("args") or {}))


def _needs(case: dict[str, object]) -> frozenset[str]:
    return frozenset(str(tag) for tag in as_list(case.get("needs") or []))


def questions() -> list[Question]:
    return [
        Question(
            id=str(q["id"]),
            review=str(q["review"]),
            ask=str(q["ask"]),
            call=_call(q["call"]),
            expect=as_map(q["expect"]),
            max_bytes=int(str(q["max_bytes"])),
            needs=_needs(q),
        )
        for q in maps(_load()["questions"])
    ]


def probes() -> list[Probe]:
    return [
        Probe(
            id=str(p["id"]),
            call=_call(p["call"]),
            expect=str(p["expect"]),
            refs=[str(ref) for ref in as_list(p.get("refs") or [])],
            needs=_needs(p),
        )
        for p in maps(_load()["probes"])
    ]


def as_params(cases: list[Question] | list[Probe]) -> list[object]:
    """One `pytest.param` per case, with its ratchet marked."""
    params: list[object] = []
    for case in cases:
        marks: list[pytest.MarkDecorator] = []
        missing = case.needs - CAPABILITIES
        if missing:
            marks.append(pytest.mark.xfail(strict=True, reason=f"needs {sorted(missing)}"))
        params.append(pytest.param(case, id=case.id, marks=marks))
    return params
