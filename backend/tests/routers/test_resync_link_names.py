"""Change 5 (id-link-format): name-resync verb + validate_vault id-mismatch finding."""

from __future__ import annotations

import random
import re
from typing import TYPE_CHECKING

import pytest

from a2kay.routers.admin import AdminRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.links import names as link_names
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.graph.store import GraphStore

    type Hold = Callable[[], AbstractAsyncContextManager[object]]


def _setup(tmp_path: Path) -> tuple[AdminRouter, EntityRouter, GraphRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = v.entity_router()
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=None, events=None)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return admin, entity, graph_router, layout


def _renamed(entity: EntityRouter, body: str) -> None:
    """A note linking project/199 by the title it had, "Stale", before it was renamed "Real Title"."""
    run(entity.create(type_="project", id_="199", title="Stale", body="Notes.\n"))
    run(entity.create(type_="note", title="N1", body=body))
    version = run(entity.read(ref="project/199", section="*")).meta.version
    run(entity.update(ref="project/199", version=version, title="Real Title"))


def test_resync_updates_stale_display_name(tmp_path: Path) -> None:
    admin, entity, _, layout = _setup(tmp_path)
    _renamed(entity, "See [[project/199|Stale]] here.\n")
    run(admin.reindex())

    result = run(admin.resync_link_names())
    assert result.links_updated == 1
    assert result.files_changed == 1
    body = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert "[[project/199|Real Title]]" in body
    assert "Stale" not in body


def test_resync_is_idempotent(tmp_path: Path) -> None:
    admin, entity, _, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="199", title="Real Title", body="Notes.\n"))
    run(entity.create(type_="note", title="N1", body="See [[project/199|Real Title]].\n"))
    run(admin.reindex())

    result = run(admin.resync_link_names())
    assert result.links_updated == 0  # already in sync → nothing rewritten


def test_resync_leaves_anchor_untouched(tmp_path: Path) -> None:
    admin, entity, _, layout = _setup(tmp_path)
    _renamed(entity, "[[project/199|Stale]]\n")
    run(admin.reindex())
    run(admin.resync_link_names())
    body = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert "project/199" in body  # anchor preserved


def test_resync_leaves_a_code_span_example_alone(tmp_path: Path) -> None:
    # A [[anchor|name]] inside `code` or a fence is documentation of the syntax, not a link.
    admin, entity, _, layout = _setup(tmp_path)
    _renamed(entity, "Write `[[project/199|Stale]]` to link.\n\n```\n[[project/199|Stale]]\n```\n\nLive: [[project/199|Stale]]\n")
    run(admin.reindex())

    result = run(admin.resync_link_names())
    assert result.links_updated == 1  # only the prose link, not the two examples
    text = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert text.count("[[project/199|Stale]]") == 2  # both examples preserved verbatim
    assert "Live: [[project/199|Real Title]]" in text


def _three_notes_on_a_renamed_project(entity: EntityRouter) -> None:
    run(entity.create(type_="project", id_="199", title="Stale", body="Notes.\n"))
    for title in ("N1", "N2", "N3"):
        run(entity.create(type_="note", title=title, body=f"{title} sees [[project/199|Stale]].\n"))
    version = run(entity.read(ref="project/199", section="*")).meta.version
    run(entity.update(ref="project/199", version=version, title="Real Title"))


def test_a_sliced_resync_ends_as_an_unsliced_one_when_an_agent_writes_between_slices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Phase two of the resync, one file per slice, with an agent's write landing after the first slice:
    # N2 is edited to drop its stale link, N3 is retitled and keeps its link. The end state is the one a
    # resync run after those edits gives: N1 and N3 retitled, N3's new title kept, N2 as the agent left it.
    admin, entity, _, layout = _setup(tmp_path)
    _three_notes_on_a_renamed_project(entity)
    run(admin.reindex())
    real = link_names.run_sliced

    async def agent_writes_between_slices(
        items: Iterable[str], work: Callable[[str], None], *, hold: Hold | None = None, budget: float | None = None
    ) -> None:
        if hold is None:
            await real(items, work, hold=hold, budget=budget)
            return
        first, *rest = list(items)
        await real([first], work, hold=hold, budget=0)
        n2 = (await entity.read(ref="note/n2")).meta.version
        await entity.update(ref="note/n2", version=n2, body="N2 no longer links.\n")
        n3 = (await entity.read(ref="note/n3")).meta.version
        await entity.update(ref="note/n3", version=n3, title="N3 renamed")
        await real(rest, work, hold=hold, budget=0)

    monkeypatch.setattr(link_names, "run_sliced", agent_writes_between_slices)

    result = run(admin.resync_link_names())

    notes = {n: (layout.vault_root / "Notes" / f"{n}.md").read_text(encoding="utf-8") for n in ("n1", "n2", "n3")}
    assert "[[project/199|Real Title]]" in notes["n1"]
    assert "[[project/199" not in notes["n2"]
    assert "N3 sees [[project/199|Real Title]]." in notes["n3"]
    assert "title: N3 renamed" in notes["n3"]  # the agent's edit survives the rewrite
    assert (result.links_updated, result.files_changed) == (2, 2)


def test_the_scan_of_the_vault_holds_no_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    admin, entity, _, _ = _setup(tmp_path)
    _three_notes_on_a_renamed_project(entity)
    run(admin.reindex())
    guard = admin._write_scope.guard._lock
    held_during_scan: list[bool] = []
    real_plan = link_names._plan

    def spy(
        vault: Path, rel: str, schemas: dict[str, EntityType], graph: GraphStore, containers: dict[str, EntityURI | None] | None = None
    ) -> object:
        held_during_scan.append(guard.locked())
        return real_plan(vault, rel, schemas, graph, containers)

    monkeypatch.setattr(link_names, "_plan", spy)

    run(admin.resync_link_names())

    # The scan's calls (every file) hold nothing; only the rewrites, one per file found, run under the lock.
    assert held_during_scan.count(False) >= 4
    assert held_during_scan.count(True) == 3


_TITLES = ("Alpha One", "Beta Two", "Gamma Three", "Delta Four")
_DISPLAY_NAME = re.compile(r"\|[^\]]*\]\]")


async def _version(entity: EntityRouter, ref: str) -> str:
    return (await entity.read(ref=ref, section="*")).meta.version


class _Agent:
    """Writes between the slices of a resync, as an agent does: notes edited, created and deleted, projects retitled."""

    def __init__(self, entity: EntityRouter, rng: random.Random, titles: dict[str, str], notes: dict[str, str]) -> None:
        self.entity, self.rng, self.titles, self.notes = entity, rng, titles, notes
        self.made = 0

    def body(self) -> str:
        """A body linking projects by their title as it stands (a write naming a stale title is refused), or by no title."""
        links = [
            f"[[project/{p}|{self.titles[p]}]]" if self.rng.random() < 0.8 else f"[[project/{p}]]"
            for p in self.rng.choices(sorted(self.titles), k=3)
        ]
        return "Text " + " and ".join(links[: self.rng.randint(0, 3)]) + ".\n"

    async def __call__(self) -> None:
        kind = self.rng.choice(("edit", "edit", "retitle", "delete", "create"))
        if kind == "retitle":
            project = self.rng.choice(sorted(self.titles))
            self.titles[project] = self.rng.choice(_TITLES)
            await self.entity.update(
                ref=f"project/{project}", version=await _version(self.entity, f"project/{project}"), title=self.titles[project]
            )
        elif kind == "create":
            self.made += 1
            body = self.body()
            self.notes[(await self.entity.create(type_="note", title=f"Late {self.made}", body=body)).ref] = body
        elif self.notes:
            ref = self.rng.choice(sorted(self.notes))
            if kind == "delete":
                await self.entity.delete(ref=ref, version=await _version(self.entity, ref))
                del self.notes[ref]
            else:
                body = self.body()
                await self.entity.update(ref=ref, version=await _version(self.entity, ref), body=body)
                self.notes[ref] = body


@pytest.mark.parametrize("seed", range(6))
def test_a_resync_with_agent_writes_between_its_slices_loses_none_and_a_second_run_settles_the_rest(
    tmp_path: Path, seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every file is its own slice, and after most of them an agent writes: a body edited, a note created or deleted, a project
    # retitled. No write is lost to a rewrite planned before it (the notes read as the agent last left them, but for display
    # names), and a link made stale after its file was scanned is the next run's, which leaves none.
    rng = random.Random(seed)  # noqa: S311 — a seeded draw of test writes, not a secret
    admin, entity, _, layout = _setup(tmp_path)
    titles = {p: f"Old {p}" for p in ("11", "12", "13")}
    for project, title in titles.items():
        run(entity.create(type_="project", id_=project, title=title, body="Fictional.\n"))
    notes: dict[str, str] = {}
    agent = _Agent(entity, rng, titles, notes)
    for i in range(rng.randint(3, 9)):
        body = agent.body()
        notes[run(entity.create(type_="note", title=f"N{i}", body=body)).ref] = body
    for project in list(titles):
        if rng.random() < 0.7:  # retitled behind its links, which is what a resync is for
            titles[project] = rng.choice(_TITLES)
            run(entity.update(ref=f"project/{project}", version=run(_version(entity, f"project/{project}")), title=titles[project]))
    run(admin.reindex())
    real = link_names.run_sliced

    async def slice_by_slice(
        items: Iterable[str], work: Callable[[str], None], *, hold: Hold | None = None, budget: float | None = None
    ) -> None:
        for item in list(items):
            await real([item], work, hold=hold, budget=0)
            if rng.random() < 0.6:
                await agent()

    monkeypatch.setattr(link_names, "run_sliced", slice_by_slice)
    run(admin.resync_link_names())
    monkeypatch.setattr(link_names, "run_sliced", real)

    def text_of(ref: str) -> str:
        return (layout.vault_root / "Notes" / f"{ref.split('/')[1]}.md").read_text(encoding="utf-8").split("---\n", 2)[2]

    for ref, body in notes.items():
        assert _DISPLAY_NAME.sub("]]", text_of(ref)) == _DISPLAY_NAME.sub("]]", body), f"seed {seed}: {ref}"
    run(admin.resync_link_names())
    third = run(admin.resync_link_names())
    assert (third.links_updated, third.files_changed) == (0, 0), f"seed {seed}"
    for ref in notes:
        for project, shown in re.findall(r"\[\[project/(\d+)\|([^\]]*)\]\]", text_of(ref)):
            assert shown == titles[project], f"seed {seed}: {ref}"
