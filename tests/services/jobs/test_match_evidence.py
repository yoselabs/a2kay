"""match-evidence — the kernel-pack job that asks whether a document bears on a claim.

Driven against a real `JobContext` over real routers: the job's whole contract is what
it writes back through `ctx` (asks, then an update of one claim), so a fake ctx would
test nothing that matters.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.bootstrap.jobs import match_evidence
from a2kay.jobsdk.ctx import JobContext
from tests._helpers import latest, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

_CLAIM = "Robin works at Acme"
_OTHER = "Robin lives in Lisbon"


class _World:
    def __init__(self, c: Components) -> None:
        self.c = c
        self.ctx = JobContext(
            entity_router=c.entity_router, graph_router=c.graph_router, meta_router=c.meta_router, search_router=c.search_router
        )
        run(self.c.entity_router.create(type_="project", id_="7", frontmatter={"title": "Acme Rollout"}))

    def claim(self, title: str = _CLAIM, **fm: Any) -> str:
        created = run(self.c.entity_router.create(type_="claim", parent="project/7", frontmatter={"title": title, **fm}))
        return created.uri

    def artifact(self, slug: str = "offer", **fm: Any) -> str:
        created = run(
            self.c.entity_router.create(type_="artifact", slug=slug, parent="project/7", frontmatter={"title": "Signed offer", **fm})
        )
        return created.uri

    def job(self, *uris: str) -> dict[str, Any]:
        return match_evidence.run(self.ctx, {"node_uris": list(uris)} if uris else {})

    def asks(self) -> list[dict[str, Any]]:
        return [self.ctx.read(type_="ask", id_=a.id).frontmatter for a in self.ctx.graph.query(type_="ask").items]

    def answer(self, value: str, claim_uri: str) -> None:
        for summary in self.ctx.graph.query(type_="ask").items:
            ask = self.ctx.read(type_="ask", id_=summary.id)
            if ask.frontmatter["payload"]["claim"] == claim_uri:
                self.ctx.update(type_="ask", id_=summary.id, version=ask.version, frontmatter={"answer": value})

    def fields(self, claim_uri: str) -> dict[str, Any]:
        type_, id_ = claim_uri.removeprefix("kay://entity/").split("/", 1)
        return dict(self.ctx.read(type_=type_, id_=id_).frontmatter)


def _world(tmp_path: Path) -> _World:
    return _World(init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg"))


def test_a_document_beside_the_claim_is_asked_about(tmp_path: Path) -> None:
    w = _world(tmp_path)
    claim = w.claim()
    uri = w.artifact()

    w.job(uri)

    (ask,) = w.asks()
    assert ask["options"] == ["supports", "contradicts", "unrelated"]
    assert ask["asked_by"] == "match-evidence"
    assert _CLAIM in ask["title"]
    assert ask["payload"]["claim"] == claim
    assert ask["payload"]["document"] == uri
    assert "evidence" not in w.fields(claim), "matching never writes evidence"


def test_a_note_is_not_evidence(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.claim()
    created = run(w.c.entity_router.create(type_="note", slug="idea", frontmatter={"title": "Idea"}))

    w.job(created.uri)

    assert w.asks() == []


def test_supports_backs_the_claim_and_leaves_the_others(tmp_path: Path) -> None:
    w = _world(tmp_path)
    claim, other = w.claim(), w.claim(_OTHER)
    uri = w.artifact()
    w.job(uri)
    w.answer("supports", claim)

    out = w.job()

    assert out["applied"] == 1
    assert w.fields(claim)["evidence"] == [{"ref": "artifact/offer", "title": "Signed offer"}]
    assert "evidence" not in w.fields(other)
    assert [a["payload"]["claim"] for a in w.asks()] == [other], "the unanswered ask stays"


def test_contradicts_becomes_counter_evidence(tmp_path: Path) -> None:
    w = _world(tmp_path)
    claim = w.claim()
    w.job(w.artifact())
    w.answer("contradicts", claim)

    w.job()

    assert w.fields(claim)["counter_evidence"] == [{"ref": "artifact/offer", "title": "Signed offer"}]


def test_unrelated_is_remembered_and_never_asked_again(tmp_path: Path) -> None:
    w = _world(tmp_path)
    claim = w.claim()
    uri = w.artifact()
    w.job(uri)
    w.answer("unrelated", claim)
    w.job()

    w.job(uri)

    assert w.fields(claim)["rejected_evidence"] == [{"ref": "artifact/offer", "title": "Signed offer"}]
    assert w.asks() == []


def test_an_open_ask_is_not_asked_twice(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.claim()
    uri = w.artifact()

    w.job(uri)
    w.job(uri)

    assert len(w.asks()) == 1


def test_a_claim_backed_by_a_documented_document_is_not_open(tmp_path: Path) -> None:
    w = _world(tmp_path)
    first = w.artifact("contract", title="Contract")
    claim = w.claim()
    run(
        w.c.entity_router.update(
            type_="claim",
            id_=claim.rsplit("/", 1)[-1],
            version=latest(w.c.entity_router, "claim", claim.rsplit("/", 1)[-1]),
            frontmatter={"evidence": ["[[artifact/contract|Contract]]"]},
        )
    )
    second = w.artifact()

    w.job(first, second)

    assert w.asks() == []


def test_a_refuted_claim_is_not_open(tmp_path: Path) -> None:
    w = _world(tmp_path)
    contract = w.artifact("contract", title="Contract")
    w.claim(status="refuted", counter_evidence=["[[artifact/contract|Contract]]"])

    w.job(contract, w.artifact())

    assert w.asks() == []


def test_the_scheduled_run_sweeps_documents(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.claim()
    w.artifact()

    out = w.job()

    assert out["mode"] == "sweep"
    assert len(w.asks()) == 1


def test_open_asks_are_capped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_evidence, "_MAX_OPEN", 2)
    w = _world(tmp_path)
    for i in range(4):
        w.claim(f"Claim {i}")
    uri = w.artifact()

    w.job(uri)
    capped = len(w.asks())
    w.answer("unrelated", w.asks()[0]["payload"]["claim"])
    w.job(uri)

    assert capped == 2
    assert len(w.asks()) == 2, "an answer makes room for one more"


@pytest.mark.model
def test_an_unlinked_document_matches_on_its_text(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.claim("Robin signed the Zorptastic offer")
    created = run(
        w.c.entity_router.create(
            type_="source", slug="scan", frontmatter={"title": "Scan"}, body="The Zorptastic offer, signed by Robin on 2026-09-01.\n"
        )
    )

    w.job(created.uri)

    (ask,) = w.asks()
    assert ask["payload"]["document"] == created.uri
