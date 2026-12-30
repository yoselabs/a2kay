from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest

from a2kay.bundled_jobs import match_evidence
from a2kay.core.typed_errors import RestrictedError
from a2kay.jobsdk.ctx import JobContext
from tests._helpers import as_str, dig, latest, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

_ASSESSMENT = "Robin works at Acme"
_OTHER = "Robin lives in Lisbon"
_URI = "kay://entity/"


class _World:
    def __init__(self, c: Components) -> None:
        self.c = c
        self.ctx = JobContext(
            entity_router=c.entity_router, graph_router=c.graph_router, meta_router=c.meta_router, search_router=c.search_router
        )
        run(self.c.entity_router.create(type_="project", id_="7", title="Acme Rollout", body="Notes.\n"))

    def assessment(self, title: str = _ASSESSMENT, **fields: object) -> str:
        created = run(
            self.c.entity_router.create(
                type_="assessment", parent="project/7", title=title, fields={"source_lost": "fixture", **fields}, body="Notes.\n"
            )
        )
        return _URI + created.ref

    def doc(self, id_: str = "offer", title: str = "Signed offer") -> str:
        links = " ".join(f"[[{r.ref}]]" for r in self.ctx.graph.query(type_="assessment").items)
        created = run(self.c.entity_router.create(type_="doc", id_=id_, parent="project/7", title=title, body=links))
        return _URI + created.ref

    def job(self, *uris: str) -> dict[str, object]:
        return match_evidence.run(self.ctx, {"node_uris": list(uris)} if uris else {})

    def asks(self) -> list[dict[str, object]]:
        reads = [self.ctx.read(ref=a.ref) for a in self.ctx.graph.query(type_="ask").items]
        return [{**r.fields, "title": r.title} for r in reads]

    def answer(self, value: str, assessment_uri: str) -> None:
        for row in self.ctx.graph.query(type_="ask").items:
            ask = self.ctx.read(ref=row.ref)
            if dig(ask.fields, "payload", "assessment") == assessment_uri:
                self.ctx.update(ref=ask.ref, version=ask.meta.version, fields={"answer": value})

    def fields(self, assessment_uri: str) -> dict[str, object]:
        return dict(self.ctx.read(ref=assessment_uri.removeprefix(_URI)).fields)


def _world(tmp_path: Path) -> _World:
    return _World(init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg"))


def test_a_document_naming_the_assessment_is_asked_about(tmp_path: Path) -> None:
    w = _world(tmp_path)
    assessment = w.assessment()
    uri = w.doc()

    w.job(uri)

    (ask,) = w.asks()
    assert ask["options"] == ["supports", "contradicts", "unrelated"]
    assert ask["asked_by"] == "match-evidence"
    assert _ASSESSMENT in as_str(ask["title"])
    assert dig(ask, "payload", "assessment") == assessment
    assert dig(ask, "payload", "document") == uri
    assert "evidence" not in w.fields(assessment), "matching never writes evidence"


def test_a_note_is_not_evidence(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.assessment()
    created = run(w.c.entity_router.create(type_="note", title="Idea"))

    w.job(_URI + created.ref)

    assert w.asks() == []


def test_supports_backs_the_assessment_and_leaves_the_others(tmp_path: Path) -> None:
    w = _world(tmp_path)
    assessment, other = w.assessment(), w.assessment(_OTHER)
    uri = w.doc()
    w.job(uri)
    w.answer("supports", assessment)

    out = w.job()

    assert out["applied"] == 1
    assert w.fields(assessment)["evidence"] == [{"ref": "doc/offer", "title": "Signed offer"}]
    assert "evidence" not in w.fields(other)
    assert [dig(a, "payload", "assessment") for a in w.asks()] == [other], "the unanswered ask stays"


def test_contradicts_becomes_counter_evidence(tmp_path: Path) -> None:
    w = _world(tmp_path)
    assessment = w.assessment()
    w.job(w.doc())
    w.answer("contradicts", assessment)

    w.job()

    assert w.fields(assessment)["counter_evidence"] == [{"ref": "doc/offer", "title": "Signed offer"}]


def test_unrelated_is_remembered_and_never_asked_again(tmp_path: Path) -> None:
    w = _world(tmp_path)
    assessment = w.assessment()
    uri = w.doc()
    w.job(uri)
    w.answer("unrelated", assessment)
    w.job()

    w.job(uri)

    assert w.fields(assessment)["rejected_evidence"] == [{"ref": "doc/offer", "title": "Signed offer"}]
    assert w.asks() == []


def test_an_open_ask_is_not_asked_twice(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.assessment()
    uri = w.doc()

    w.job(uri)
    w.job(uri)

    assert len(w.asks()) == 1


def test_an_assessment_backed_by_a_documented_document_is_not_open(tmp_path: Path) -> None:
    w = _world(tmp_path)
    first = w.doc("contract", title="Contract")
    assessment = w.assessment()
    ref = assessment.removeprefix(_URI)
    run(w.c.entity_router.update(ref=ref, version=latest(w.c.entity_router, ref), add={"evidence": ["[[doc/contract|Contract]]"]}))
    second = w.doc()

    w.job(first, second)

    assert w.asks() == []


def test_a_refuted_assessment_is_not_open(tmp_path: Path) -> None:
    w = _world(tmp_path)
    contract = w.doc("contract", title="Contract")
    w.assessment(status="refuted", counter_evidence=["[[doc/contract|Contract]]"])

    w.job(contract, w.doc())

    assert w.asks() == []


def test_the_scheduled_run_sweeps_documents(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.assessment()
    w.doc()

    out = w.job()

    assert out["mode"] == "sweep"
    assert len(w.asks()) == 1


def test_open_asks_are_capped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_evidence, "_MAX_OPEN", 2)
    w = _world(tmp_path)
    for i in range(4):
        w.assessment(f"Assessment {i}")
    uri = w.doc()

    w.job(uri)
    capped = len(w.asks())
    w.answer("unrelated", as_str(dig(w.asks()[0], "payload", "assessment")))
    w.job(uri)

    assert capped == 2
    assert len(w.asks()) == 2, "an answer makes room for one more"


@pytest.mark.parametrize("reactive", [False, True])
def test_full_queue_applies_answers_without_reading_candidates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reactive: bool) -> None:
    w = _world(tmp_path)
    uri = w.doc()
    for i in range(match_evidence._MAX_OPEN):
        w.ctx.create(type_="ask", title=f"Evidence question {i}", fields={"asked_by": "match-evidence"})
    w.ctx.create(type_="ask", title="Already answered", fields={"asked_by": "match-evidence", "answer": "unrelated"})
    query = w.ctx.graph.query

    def asks_only(**kwargs: object) -> object:
        assert kwargs.get("type_") == "ask", "the full queue must not read assessments or documents"
        return query(**kwargs)

    def no_edges(**kwargs: object) -> object:
        pytest.fail("the full queue must not read edges")

    monkeypatch.setattr(w.ctx.graph, "query", asks_only)
    monkeypatch.setattr(w.ctx.graph, "edges", no_edges)
    out = w.job(uri) if reactive else w.job()
    assert out["applied"] == 1
    assert out["asked"] == 0
    assert "waiting" in str(out).lower()
    assert "owner" in str(out).lower()


def test_an_unlinked_document_does_not_match_on_its_text(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.assessment("Robin signed the Zorptastic offer")
    created = run(
        w.c.entity_router.create(type_="source", id_="scan", title="Scan", body="The Zorptastic offer, signed by Robin on 2026-09-01.\n")
    )

    w.job(_URI + created.ref)

    assert w.asks() == []


@pytest.mark.parametrize("relation", [None, "derived_from", "about", "evidence", "counter_evidence", "rejected_evidence", "related"])
def test_only_deliberate_direct_links_make_candidates(tmp_path: Path, relation: str | None) -> None:
    w = _world(tmp_path)
    doc = w.ctx.create(type_="doc", id_="scan", title="Scan", parent="project/7")
    assessment = w.assessment()
    source, target = assessment.removeprefix(_URI), doc.ref
    if relation:
        held = w.ctx.read(ref=source)
        fields: dict[str, object] = {"source_lost": None} if relation == "derived_from" else {}
        w.ctx.update(ref=source, version=held.meta.version, fields=fields, add={relation: [target]})

    w.job()

    assert len(w.asks()) == int(relation == "related")


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("body", [False, True])
def test_direct_links_work_in_both_directions(tmp_path: Path, reverse: bool, body: bool) -> None:
    w = _world(tmp_path)
    assessment = w.assessment()
    doc = w.ctx.create(type_="source", id_="scan", title="Scan")
    source, target = (doc.ref, assessment.removeprefix(_URI)) if reverse else (assessment.removeprefix(_URI), doc.ref)
    held = w.ctx.read(ref=source)
    if body:
        w.ctx.update(ref=source, version=held.meta.version, body=f"See [[{target}]].\n")
    else:
        w.ctx.update(ref=source, version=held.meta.version, add={"related": [target]})

    w.job(assessment)

    assert len(w.asks()) == 1
    ask = w.ctx.read(ref=w.ctx.graph.query(type_="ask").items[0].ref)
    assert "directly" in (ask.body or "")


def test_a_document_linking_the_subject_is_not_a_candidate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path)
    w.assessment(about=["project/7"])
    w.ctx.create(type_="source", id_="scan", title="Scan", body="See [[project/7]].\n")
    query = w.ctx.graph.query

    def only_typed_queries(**kwargs: object) -> object:
        assert kwargs.get("type_") is not None, "a sweep starts at assessments, never at every entity"
        return query(**kwargs)

    def no_search(*args: object, **kwargs: object) -> object:
        pytest.fail("direct links never require lexical search")

    monkeypatch.setattr(w.ctx.graph, "query", only_typed_queries)
    monkeypatch.setattr(w.ctx, "search", no_search)

    w.job()

    assert w.asks() == []


@pytest.mark.parametrize("reactive", [True, False])
def test_walks_are_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reactive: bool) -> None:
    w = _world(tmp_path)
    w.assessment()
    w.assessment("Another claim")
    document = w.doc()
    for i in range(match_evidence._MAX_OPEN - 1):
        w.ctx.create(type_="ask", title=f"Waiting {i}", fields={"asked_by": "match-evidence"})
    walk = w.ctx.graph.walk
    walks = []

    def counted(*, type_: str, id_: str, steps: int = 1) -> object:
        walks.append((type_, id_, steps))
        if reactive:
            assert type_ == "doc"
        return walk(type_=type_, id_=id_, steps=steps)

    monkeypatch.setattr(w.ctx.graph, "walk", counted)
    assert (w.job(document) if reactive else w.job())["asked"] == 1
    assert len(walks) == 1


def test_sweep_budget_includes_graph_walks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path)
    w.assessment()

    def no_walk(**kwargs: object) -> object:
        pytest.fail("budget expired before walk")

    monkeypatch.setattr(w.ctx.graph, "walk", no_walk)
    assert list(match_evidence._pairs(w.ctx, [], time.monotonic() - match_evidence._SWEEP_SECONDS - 1)) == []


@pytest.mark.parametrize("restricted", ["assessment", "document"])
def test_restricted_entities_are_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, restricted: str) -> None:
    w = _world(tmp_path)
    assessment = w.assessment(sensitivity="restricted")
    document = w.doc()
    denied = assessment if restricted == "assessment" else document
    read = w.ctx.read

    def guarded(*, ref: str, section: str | None = None) -> object:
        if ref == denied.removeprefix(_URI):
            msg = "restricted entity"
            raise RestrictedError(msg)
        return read(ref=ref, section=section)

    monkeypatch.setattr(w.ctx, "read", guarded)
    assert w.job(document)["asked"] == 0
