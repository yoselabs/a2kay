"""The trust a claim reads as, derived from what it cites (``services/effective_trust.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.services.effective_trust import MAX_DEPTH, effective_trust
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter

_OBS = {"nature": "said", "date": "2026-10-09"}


class _Counting:
    """A graph that counts the calls the walk makes to it."""

    def __init__(self, graph: object) -> None:
        self._graph = graph
        self.calls = 0

    def __getattr__(self, name: str) -> object:
        target = getattr(self._graph, name)
        if not callable(target):
            return target

        def counted(*args: object, **kwargs: object) -> object:
            self.calls += 1
            return target(*args, **kwargs)

        return counted


def _vault(tmp_path: Path) -> EntityRouter:
    return build_vault(tmp_path, plugin="kernel").entity_router()


def _source(entity: EntityRouter, id_: str, **fields: object) -> None:
    run(entity.create(type_="source", id_=id_, title=id_, fields=fields))


def _observation(entity: EntityRouter, id_: str, *cited: str) -> None:
    run(
        entity.create(
            type_="observation",
            id_=id_,
            title=id_,
            fields={**_OBS, "derived_from": [f"source/{c}" for c in cited]},
            body="## Observed\nIt happened.\n",
        )
    )


def _trust(entity: EntityRouter, ref: str) -> str | None:
    return effective_trust(entity._graph, f"kay://entity/{ref}", visibility=FULL)


def test_a_citation_of_a_low_record_marks_the_claim_and_a_normal_one_does_not(tmp_path: Path) -> None:
    entity = _vault(tmp_path)
    _source(entity, "mail", trust="low")
    _source(entity, "report")
    _observation(entity, "from-mail", "mail")
    _observation(entity, "from-report", "report")
    _observation(entity, "from-both", "report", "mail")
    assert _trust(entity, "observation/from-mail") == "low"
    assert _trust(entity, "observation/from-report") is None
    assert _trust(entity, "observation/from-both") == "low"
    assert _trust(entity, "source/mail") is None, "a record's own mark is its field, not a derived one"


def test_a_chain_of_depends_on_carries_the_mark_and_a_cycle_ends(tmp_path: Path) -> None:
    entity = _vault(tmp_path)
    _source(entity, "mail", trust="low")
    _observation(entity, "o", "mail")
    run(entity.create(type_="assessment", id_="1", title="a1", body="Notes.", fields={"evidence": ["observation/o"]}))
    run(entity.create(type_="assessment", id_="2", title="a2", body="Notes.", fields={"depends_on": ["assessment/1"], "source_lost": "x"}))
    run(entity.update(ref="assessment/1", add={"depends_on": ["assessment/2"]}))
    assert _trust(entity, "assessment/2") == "low"
    assert _trust(entity, "assessment/1") == "low"


def test_a_walk_stops_at_the_depth_cap(tmp_path: Path) -> None:
    entity = _vault(tmp_path)
    _source(entity, "mail", trust="low")
    _observation(entity, "o", "mail")
    previous = "observation/o"
    for i in range(MAX_DEPTH + 1):
        link = {"evidence": [previous]} if i == 0 else {"depends_on": [previous]}
        run(entity.create(type_="assessment", id_=str(10 + i), title=f"c{i}", body="Notes.", fields={**link, "source_lost": "x"}))
        previous = f"assessment/{10 + i}"
    assert _trust(entity, "assessment/10") == "low"
    assert _trust(entity, f"assessment/{10 + MAX_DEPTH}") is None, "five levels is the bound, not unbounded work"


def test_twenty_citations_cost_the_same_graph_calls_as_one(tmp_path: Path) -> None:
    entity = _vault(tmp_path)
    for i in range(20):
        _source(entity, f"s{i}")
    _observation(entity, "one", "s0")
    _observation(entity, "many", *(f"s{i}" for i in range(20)))
    graph = _Counting(entity._graph)
    effective_trust(graph, "kay://entity/observation/one", visibility=FULL)  # type: ignore[arg-type]
    one = graph.calls
    graph.calls = 0
    effective_trust(graph, "kay://entity/observation/many", visibility=FULL)  # type: ignore[arg-type]
    assert graph.calls == one
