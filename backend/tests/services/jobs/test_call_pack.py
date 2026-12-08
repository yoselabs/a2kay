"""The context pack one call's reading job receives: attributed projects, people with their projects, speakers, the date.

Driven against a real `JobContext` over a throwaway vault; the pack is plain data, no model call.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.jobsdk.ctx import JobContext
from a2kay.services.jobs.call_pack import CallPack, closed_roster, read_pack
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


class _World:
    def __init__(self, c: Components) -> None:
        self.c = c
        self.ctx = JobContext(
            entity_router=c.entity_router, graph_router=c.graph_router, meta_router=c.meta_router, search_router=c.search_router
        )

    def create(self, type_: str, id_: str, title: str, **fields: object) -> str:
        return run(self.c.entity_router.create(type_=type_, id_=id_, title=title, fields=fields, body="Notes.\n")).ref

    def person(self, id_: str, title: str) -> str:
        return self.create("person", id_, title)

    def project(
        self,
        id_: str,
        title: str,
        *,
        aliases: list[str] | None = None,
        roster: bool = True,
        stakeholders: list[dict[str, str]] | None = None,
    ) -> str:
        fields: dict[str, object] = {}
        if aliases:
            fields["aliases"] = aliases
        if roster:
            fields["tags"] = ["roster"]
        if stakeholders:
            fields["stakeholders"] = stakeholders
        return self.create("project", id_, title, **fields)

    def call(self, id_: str = "2026-02-02_10-00-00Z", **fields: object) -> str:
        return self.create("conversation", id_, "Weekly sync", medium="call", started_at="2026-02-02T10:00:00+00:00", **fields)

    def pack(self, ref: str) -> CallPack:
        return read_pack(self.ctx, ref)


def _world(tmp_path: Path) -> _World:
    w = _World(init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg"))
    ada = w.person("ada-example", "Ada Example")
    bo = w.person("bo-sample", "Bo Sample")
    w.person("cy-nobody", "Cy Nobody")
    w.project("acme-portal", "Acme Portal", aliases=["Acme web", "portal"], stakeholders=[{"person": ada, "role": "lead"}])
    both = [{"person": ada, "role": "reviewer"}, {"person": bo, "role": "owner"}]
    w.project("fabrikam-migration", "Fabrikam Migration", aliases=["FM"], stakeholders=both)
    w.project("contoso-audit", "Contoso Audit", roster=False)
    return w


def test_the_pack_lists_the_calls_projects_people_speakers_and_date(tmp_path: Path) -> None:
    w = _world(tmp_path)
    ref = w.call(
        projects=["project/acme-portal", "project/fabrikam-migration"],
        people=["person/ada-example", "person/bo-sample"],
        speakers=[{"label": "S1", "person": "person/ada-example", "basis": "invite"}, {"label": "P1"}],
    )
    pack = w.pack(ref)
    assert pack.date == "2026-02-02"
    assert [p.ref for p in pack.roster] == ["project/acme-portal", "project/fabrikam-migration"]
    assert pack.roster[0].title == "Acme Portal"
    assert set(pack.roster[0].aliases) == {"Acme web", "portal"}
    assert {p.ref: p.projects for p in pack.people} == {
        "person/ada-example": ("project/acme-portal", "project/fabrikam-migration"),
        "person/bo-sample": ("project/fabrikam-migration",),
    }
    assert {p.ref: p.name for p in pack.people}["person/ada-example"] == "Ada Example"
    by_label = {s.label: s.person for s in pack.speakers}
    assert by_label == {"S1": "person/ada-example", "P1": None}


def test_a_call_with_no_project_attribution_has_an_empty_roster(tmp_path: Path) -> None:
    w = _world(tmp_path)
    pack = w.pack(w.call())
    assert pack.roster == ()
    assert pack.people == ()
    assert pack.speakers == ()


def test_a_person_with_no_project_is_listed_with_an_empty_project_list(tmp_path: Path) -> None:
    w = _world(tmp_path)
    pack = w.pack(w.call(people=["person/cy-nobody"]))
    assert [(p.ref, p.projects) for p in pack.people] == [("person/cy-nobody", ())]


def test_the_closed_roster_is_the_roster_tagged_projects(tmp_path: Path) -> None:
    w = _world(tmp_path)
    assert [p.ref for p in closed_roster(w.ctx)] == ["project/acme-portal", "project/fabrikam-migration"]
