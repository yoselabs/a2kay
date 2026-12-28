from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from tests._helpers import as_list, as_map, maps
from tests.contracts._ask import Call

_QUESTIONS = Path(__file__).parent.parent / "coldvault" / "questions.yml"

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
    params: list[object] = []
    for case in cases:
        marks: list[pytest.MarkDecorator] = []
        missing = case.needs - CAPABILITIES
        if missing:
            marks.append(pytest.mark.xfail(strict=True, reason=f"needs {sorted(missing)}"))
        params.append(pytest.param(case, id=case.id, marks=marks))
    return params
