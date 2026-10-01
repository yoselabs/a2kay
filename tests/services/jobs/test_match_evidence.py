"""match-evidence — the kernel-pack job that asks whether a document backs a claim.

Driven against a real `JobContext` over real routers: the job's whole contract is what
it writes back through `ctx` (asks, then keyed updates of one statement), so a fake ctx
would test nothing that matters.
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

    def project(self, statements: list[dict[str, Any]]) -> None:
        run(
            self.c.entity_router.create(
                type_="project", id_="7", slug="acme", frontmatter={"title": "Acme Rollout", "statements": statements}
            )
        )

    def artifact(self, slug: str = "offer", **fm: Any) -> str:
        created = run(
            self.c.entity_router.create(type_="artifact", slug=slug, parent="project/7", frontmatter={"title": "Signed offer", **fm})
        )
        return created.uri

    def job(self, *uris: str) -> dict[str, Any]:
        return match_evidence.run(self.ctx, {"node_uris": list(uris)} if uris else {})

    def asks(self) -> list[dict[str, Any]]:
        return [self.ctx.read(type_="ask", id_=a.id).frontmatter for a in self.ctx.graph.query(type_="ask").items]

    def answer(self, value: str, claim: str = _CLAIM) -> None:
        for summary in self.ctx.graph.query(type_="ask").items:
            ask = self.ctx.read(type_="ask", id_=summary.id)
            if ask.frontmatter["payload"]["content"] == claim:
                self.ctx.update(type_="ask", id_=summary.id, version=ask.version, frontmatter={"answer": value})

    def statements(self) -> list[dict[str, Any]]:
        return [dict(s) for s in self.ctx.read(type_="project", id_="7").frontmatter["statements"]]


def _world(tmp_path: Path) -> _World:
    return _World(init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg"))


def test_a_document_in_the_claims_project_is_asked_about(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": _CLAIM}])
    uri = w.artifact()

    w.job(uri)

    (ask,) = w.asks()
    assert ask["options"] == ["accept", "reject"]
    assert ask["asked_by"] == "match-evidence"
    assert _CLAIM in ask["title"]
    assert ask["payload"]["content"] == _CLAIM
    assert ask["payload"]["owner"] == "kay://entity/project/7"
    assert ask["payload"]["document"] == uri
    assert w.statements() == [{"content": _CLAIM}], "matching never writes evidence"


def test_a_note_is_not_evidence(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": _CLAIM}])
    created = run(w.c.entity_router.create(type_="note", slug="idea", frontmatter={"title": "Idea"}))

    w.job(created.uri)

    assert w.asks() == []


def test_accept_backs_the_claim_and_keeps_its_siblings(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": _CLAIM}, {"content": _OTHER}])
    uri = w.artifact()
    w.job(uri)
    w.answer("accept")

    out = w.job()

    assert out["applied"] == 1
    (claim, other) = w.statements()
    assert claim["content"] == _CLAIM
    assert claim["evidence"] == ["[[artifact/offer|Signed offer]]"]
    assert other == {"content": _OTHER}
    assert [a["payload"]["content"] for a in w.asks()] == [_OTHER], "the unanswered ask stays"


def test_reject_is_remembered_and_never_asked_again(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": _CLAIM}])
    uri = w.artifact()
    w.job(uri)
    w.answer("reject")
    w.job()

    w.job(uri)

    assert w.statements()[0]["rejected_evidence"] == ["[[artifact/offer|Signed offer]]"]
    assert w.asks() == []


def test_an_open_ask_is_not_asked_twice(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": _CLAIM}])
    uri = w.artifact()

    w.job(uri)
    w.job(uri)

    assert len(w.asks()) == 1


def test_a_backed_claim_is_not_open(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": _CLAIM}])
    first = w.artifact("contract", title="Contract")
    statements = [{"content": _CLAIM, "evidence": ["[[artifact/contract|Contract]]"]}]
    run(
        w.c.entity_router.update(
            type_="project", id_="7", version=latest(w.c.entity_router, "project", "7"), frontmatter={"statements": statements}
        )
    )
    second = w.artifact()

    w.job(first, second)

    assert w.asks() == []


def test_the_scheduled_run_sweeps_documents(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": _CLAIM}])
    w.artifact()

    out = w.job()

    assert out["mode"] == "sweep"
    assert len(w.asks()) == 1


def test_open_asks_are_capped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_evidence, "_MAX_OPEN", 2)
    w = _world(tmp_path)
    w.project([{"content": f"Claim {i}"} for i in range(4)])
    uri = w.artifact()

    w.job(uri)
    capped = len(w.asks())
    w.answer("reject", claim=w.asks()[0]["payload"]["content"])
    w.job(uri)

    assert capped == 2
    assert len(w.asks()) == 2, "an answer makes room for one more"


@pytest.mark.model
def test_an_unlinked_document_matches_on_its_text(tmp_path: Path) -> None:
    w = _world(tmp_path)
    w.project([{"content": "Robin signed the Zorptastic offer"}])
    created = run(
        w.c.entity_router.create(
            type_="source", slug="scan", frontmatter={"title": "Scan"}, body="The Zorptastic offer, signed by Robin on 2026-09-01.\n"
        )
    )

    w.job(created.uri)

    (ask,) = w.asks()
    assert ask["payload"]["document"] == created.uri
