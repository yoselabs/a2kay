"""A reindex made of slices, with agent writes landing between them, ends where a whole index of the files ends.

The reindex gives the write guard back between slices (``core/sliced.py``), and an agent's write lands there
by the path every write takes: the file, then ``IndexSet.apply``. Two seeded runs draw those writes and drop
one after most slices of both models, the listing of the vault's files included. At the end the graph and the
search chunks must equal a fresh index of the files as they then stand. The first run writes files itself (a
file written, retitled, deleted, renamed, a container moved with everything under it); the second goes through
the entity router, with containers marked and children moved, and checks after every slice that no node and no
chunk is below the level a fresh index gives it, which is what a reader who may not see it would be shown.
"""

from __future__ import annotations

import asyncio
import random
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.sensitivity import FULL
from a2kay.core.write_guard import WriteGuard
from a2kay.services import indexes
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.indexes import IndexSet
from a2kay.services.search.index import SearchStore
from tests._helpers import run
from tests._vault import init_and_build
from tests.services.test_derivation_equivalence import _ORGS, _pool, _random_text, _schemas, _snapshot, _write

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable
    from pathlib import Path

    from a2kay.app import Components

_CHUNKS = "SELECT file, node_uri, type, line, body, sens FROM search_chunks"


class _Schemas:
    schemas = _schemas()


def _chunks(store: SearchStore) -> list[tuple[str, ...]]:
    return sorted(tuple(str(v) for v in row) for row in store._rows(_CHUNKS))


def _slice_by_slice(
    monkeypatch: pytest.MonkeyPatch, rng: random.Random, agent: Callable[[], Awaitable[None]], watch: Callable[[], None] = lambda: None
) -> None:
    """Make every item of a reindex a slice of its own, and after most of them let an agent write."""
    real = indexes.run_sliced

    async def sliced(items: Iterable[Any], work: Callable[[Any], None], **kwargs: Any) -> None:
        kwargs["budget"] = 0
        for item in list(items):
            await real([item], work, **kwargs)
            watch()
            if rng.random() < 0.6:
                await agent()
                watch()

    monkeypatch.setattr(indexes, "run_sliced", sliced)


class _Files:
    """A vault of fictional files and the agent that writes to it: each write is the file, then the index set's ``apply``."""

    def __init__(self, rng: random.Random, live: Path, index_set: IndexSet, guard: WriteGuard) -> None:
        self.rng, self.live, self.index_set, self.guard = rng, live, index_set, guard
        self.pool = _pool()
        self.on_disk: set[str] = set()

    def write(self, rel: str) -> None:
        _write(self.live, rel, _random_text(self.rng, rel, self.pool))
        self.on_disk.add(rel)

    def remove(self, rel: str) -> None:
        (self.live / rel).unlink(missing_ok=True)
        self.on_disk.discard(rel)

    def move_container(self) -> tuple[list[str], list[str]]:
        """An org's folder to the other org's: what the move writes and what it removes."""
        src = self.rng.choice(_ORGS)
        dst = next(o for o in _ORGS if o != src)
        old = [p for p in sorted(self.on_disk) if p.startswith(f"Orgs/{src}/")]
        if any(p.startswith(f"Orgs/{dst}/") for p in self.on_disk):
            return [], []
        for rel in old:
            self.remove(rel)
        new = [rel.replace(src, dst) for rel in old if rel.replace(src, dst) in self.pool]
        for rel in new:
            self.write(rel)
        return new, old

    def draw(self) -> tuple[list[str], list[str]]:
        """One agent write picked at random: the paths it writes and the paths it removes."""
        kind = self.rng.choice(("write", "write", "retitle", "delete", "rename", "move"))
        if kind == "write":
            return [self.rng.choice(self.pool)], []
        if kind == "move":
            return self.move_container()
        if not self.on_disk:
            return [], []
        rel = self.rng.choice(sorted(self.on_disk))
        free = [p for p in self.pool if p not in self.on_disk]
        if kind == "rename":
            return ([self.rng.choice(free)], [rel]) if free else ([], [])
        return ([rel], []) if kind == "retitle" else ([], [rel])

    async def agent(self) -> None:
        async with self.guard:
            changed, removed = self.draw()
            for rel in removed:
                self.remove(rel)
            for rel in changed:
                self.write(rel)
            self.index_set.apply(changed=changed, removed=removed)


@pytest.mark.parametrize("seed", range(12))
def test_a_reindex_with_files_written_between_its_slices_ends_as_a_whole_index_does(
    tmp_path: Path, seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = random.Random(seed)  # noqa: S311 — a seeded draw of test writes, not a secret
    graph = GraphStore.open(":memory:")
    search = SearchStore.open(tmp_path / "search.sqlite")
    search.levels = graph.levels
    guard = WriteGuard()
    live = tmp_path / "live"
    files = _Files(rng, live, IndexSet.of(live, _Schemas(), graph, search), guard)
    for rel in rng.sample(files.pool, rng.randint(6, 16)):
        files.write(rel)
    index_vault(live, _schemas(), graph)
    if rng.random() < 0.8:  # a cold search index is built whole instead
        search.build(live, _schemas())
    for _ in range(rng.randint(0, 5)):  # drift: files changed behind the index's back, which is what a reindex is for
        rel = rng.choice(files.pool)
        files.remove(rel) if rel in files.on_disk and rng.random() < 0.5 else files.write(rel)
    _slice_by_slice(monkeypatch, rng, files.agent)

    asyncio.run(files.index_set.rebuild(guard))

    with GraphStore.open(":memory:") as fresh:
        index_vault(live, _schemas(), fresh)
        expected = _snapshot(fresh)
        whole = SearchStore.open(tmp_path / "whole.sqlite")
        whole.levels = fresh.levels
        whole.build(live, _schemas())
        expected_chunks = _chunks(whole)
    actual = _snapshot(graph)
    for part in ("nodes", "edges", "props", "levels"):
        assert actual[part] == expected[part], f"seed {seed}: {part} {sorted(set(actual[part]) ^ set(expected[part]), key=str)}"
    assert _chunks(search) == expected_chunks, f"seed {seed}: search chunks"


# --- through the entity router, with containers marked and children moved ------------------------


async def _version(c: Components, ref: str) -> str:
    return (await c.entity_router.read(ref=ref, section="*")).meta.version


class _Agent:
    """Writes by the entity router: children created, edited, moved between projects and deleted, projects marked and retitled."""

    def __init__(self, c: Components, rng: random.Random, projects: list[str], children: list[str]) -> None:
        self.c, self.rng, self.projects, self.children = c, rng, projects, children
        self.made = 0

    async def __call__(self) -> None:
        e = self.c.entity_router
        kind = self.rng.choice(("create", "delete", "move", "mark", "retitle", "body"))
        project = self.rng.choice(self.projects)
        try:
            if kind == "create":
                self.made += 1
                made = await e.create(
                    type_="option",
                    title=f"New {self.made}",
                    fields={"source_lost": "fictional"},
                    parent=project,
                    body=f"See [[{self.rng.choice(self.projects)}]].\n",
                )
                self.children.append(made.ref)
            elif kind == "mark":
                mark = self.rng.choice(("private", "restricted", None))
                await e.update(ref=project, version=await _version(self.c, project), fields={"sensitivity": mark})
            elif kind == "retitle":
                title = self.rng.choice(("Alpha", "Beta", "Gamma", "Delta"))
                await e.update(ref=project, version=await _version(self.c, project), title=title)
            elif self.children:
                await self.touch_a_child(kind, project)
        except Exception:  # noqa: BLE001 — a refusal (a name taken, a link still held) is an answer; the index must still agree
            return

    async def touch_a_child(self, kind: str, project: str) -> None:
        e = self.c.entity_router
        child = self.rng.choice(self.children)
        version = await _version(self.c, child)
        if kind == "delete":
            await e.delete(ref=child, version=version)
            self.children.remove(child)
        elif kind == "move":
            await e.update(ref=child, version=version, parent=project)
        else:
            await e.update(ref=child, version=version, body=f"Now [[{project}]] and [[{self.rng.choice(self.children)}]].\n")


def _no_node_or_chunk_below_a_fresh_index(c: Components, scratch: Path, seed: int) -> None:
    vault = c.layout.vault_root
    with GraphStore.open(":memory:") as fresh:
        index_vault(vault, c.ontology.schemas, fresh)
        levels = {n.uri: n.sensitivity_eff for n in fresh.all_nodes(visibility=FULL)}
        whole = SearchStore.open(scratch)
        whole.levels = fresh.levels
        whole.build(vault, c.ontology.schemas)
        sens = {(r[0], r[1], r[3], r[4]): int(r[5]) for r in whole._rows(_CHUNKS)}
    for node in c.graph.all_nodes(visibility=FULL):
        assert node.sensitivity_eff >= levels.get(node.uri, 0), f"seed {seed}: {node.uri} shown below its level"
    for row in c.search._rows(_CHUNKS):
        assert int(row[5]) >= sens.get((row[0], row[1], row[3], row[4]), 0), f"seed {seed}: a chunk of {row[1]} stamped below its level"
    scratch.unlink()


# Seeds 7, 8, 10 and 12 are draws that showed a child of a marked project as public between its batch and the end of
# the pass, before a pass that clears a node's edges bound its container again.
@pytest.mark.parametrize("seed", [1, 7, 8, 10, 12])
def test_a_reindex_with_writes_between_its_slices_never_shows_a_node_below_its_level(
    tmp_path: Path, seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = random.Random(seed)  # noqa: S311 — a seeded draw of test writes, not a secret
    c = init_and_build("slices", vault_root=tmp_path / "v", config_root=tmp_path / "c", plugin="kernel")
    projects = [run(c.entity_router.create(type_="project", title=t, body="Fictional.\n")).ref for t in ("Alpha", "Beta", "Gamma")]
    children = [
        run(
            c.entity_router.create(
                type_="option", title=f"Pick {i}", fields={"source_lost": "fictional"}, parent=rng.choice(projects), body="Kept.\n"
            )
        ).ref
        for i in range(rng.randint(2, 6))
    ]
    run(c.retrieval.ensure_search(c.write_scope.guard))
    agent = _Agent(c, rng, projects, children)
    scratch = tmp_path / "scratch.sqlite"
    _slice_by_slice(monkeypatch, rng, agent, lambda: _no_node_or_chunk_below_a_fresh_index(c, scratch, seed))

    run(c.admin_router.reindex())

    with GraphStore.open(":memory:") as fresh:
        index_vault(c.layout.vault_root, c.ontology.schemas, fresh)
        expected = _snapshot(fresh)
    actual = _snapshot(c.graph)
    for part in ("nodes", "edges", "props", "levels"):
        assert actual[part] == expected[part], f"seed {seed}: {part}"


# --- a reindex that does not finish -------------------------------------------------------------


@pytest.mark.parametrize("how", ["raises", "is_cancelled"])
def test_a_reindex_that_stops_midway_frees_the_guard_and_the_next_one_finishes_it(
    tmp_path: Path, how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Stopped between two batches of the graph pass (so before the prune and the bind that end it), by an error or by a
    # client leaving. The guard is free, an ordinary write still works, and a second reindex ends where a whole index does.
    c = init_and_build("stops", vault_root=tmp_path / "v", config_root=tmp_path / "c", plugin="kernel")
    run(c.entity_router.create(type_="project", title="Alpha", body="Alpha.\n"))
    for title in ("Beta", "Gamma"):
        run(c.entity_router.create(type_="project", title=title, body=f"{title} links [[project/alpha]].\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    (c.layout.vault_root / "Projects" / "beta" / "README.md").unlink()  # drift the pass would prune
    marker = "SELECT value FROM search_meta WHERE key = 'built_at'"
    built_at = c.search._rows(marker)
    real = indexes.run_sliced

    async def stop_after_the_first_slice(items: Iterable[Any], work: Callable[[Any], None], **kwargs: Any) -> None:
        kwargs["budget"] = 0
        await real(list(items)[:1], work, **kwargs)
        if kwargs.get("hold") is not None:
            raise RuntimeError("boom") if how == "raises" else asyncio.CancelledError

    monkeypatch.setattr(indexes, "run_sliced", stop_after_the_first_slice)
    with pytest.raises(RuntimeError if how == "raises" else asyncio.CancelledError):
        run(c.admin_router.reindex())
    monkeypatch.setattr(indexes, "run_sliced", real)

    assert not c.write_scope.guard._lock.locked()
    assert c.search._rows(marker) == built_at  # the search pass never began, so its pass is not marked done
    run(c.entity_router.create(type_="project", title="Delta", body="Written after a reindex that stopped.\n"))
    run(c.admin_router.reindex())
    with GraphStore.open(":memory:") as fresh:
        index_vault(c.layout.vault_root, c.ontology.schemas, fresh)
        expected = _snapshot(fresh)
    actual = _snapshot(c.graph)
    for part in ("nodes", "edges", "props", "levels"):
        assert actual[part] == expected[part], part
