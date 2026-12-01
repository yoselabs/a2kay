"""The vault revision moves on every way the vault's replies can change (a2kay-gail).

An HTTP layer builds ``ETag = hash(revision, operation, args, contract)`` *before* running a
read verb. A write that does not move the revision would make a stale ``304`` show old data
silently, so each path that changes what a read returns is pinned here: every write verb, an
external file edit (the watcher), a reconcile and a reindex.
"""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.services.history.watcher import make_fs_watcher_service
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path

    from a2kay.app import Components


def _revision(components: Components) -> str:
    return components.write_scope.guard.revision


async def _seed(c: Components) -> None:
    await c.entity_router.create(type_="project", id_="9", title="Nine", body="What: nine. Why: test. Scope: none. Out of scope: all.")
    await c.entity_router.create(type_="note", id_="n1", title="Note one")


async def _update(c: Components) -> None:
    read = await c.entity_router.read(ref="note/n1")
    await c.entity_router.update(ref="note/n1", version=read.meta.version, title="Renamed")


async def _update_adds_backlink(c: Components) -> None:
    """A reply carrying backlinks changes when another entity starts linking to it: the per-entity version cannot see that."""
    target = (await c.entity_router.read(ref="project/9")).meta.version
    source = (await c.entity_router.read(ref="note/n1")).meta.version
    await c.entity_router.update(ref="note/n1", version=source, body="see [[project/9]]")
    # The target's own file, hence its per-entity version, is untouched: only the revision tells its reply changed.
    assert (await c.entity_router.read(ref="project/9")).meta.version == target


async def _delete(c: Components) -> None:
    await c.entity_router.delete(ref="note/n1")


async def _feedback(c: Components) -> None:
    await c.meta_router.feedback(situation="s", friction="f")


async def _write_distilled(c: Components) -> None:
    await c.entity_router.write_distilled(ref="project/9", body="overlay")


async def _profile_set(c: Components) -> None:
    await c.admin_router.profile_set(body="Robin", frontmatter={"title": "Robin"})


async def _constitution_set(c: Components) -> None:
    await c.ontology_router.constitution_set(body="rules")


async def _reindex(c: Components) -> None:
    await c.admin_router.reindex()


async def _reconcile(c: Components) -> None:
    """Reconcile of a file edited behind a2kay's back: the index it repairs is part of every reply."""
    note = c.layout.vault_root / "Notes" / "n1.md"
    note.write_text(note.read_text(encoding="utf-8") + "\n\nEdited out of band.\n", encoding="utf-8")
    await c.admin_router.reconcile()


_WRITES: dict[str, Callable[[Components], Awaitable[None]]] = {
    "create": lambda c: c.entity_router.create(type_="note", id_="n2", title="Two"),  # type: ignore[dict-item]
    "update": _update,
    "update-adds-backlink": _update_adds_backlink,
    "delete": _delete,
    "feedback": _feedback,
    "write_distilled": _write_distilled,
    "profile_set": _profile_set,
    "constitution_set": _constitution_set,
    "reindex": _reindex,
    "reconcile": _reconcile,
}


@pytest.mark.parametrize("verb", sorted(_WRITES))
def test_a_stale_etag_never_survives_a_write(tmp_path: Path, verb: str) -> None:
    components = init_and_build("revision", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def scenario() -> tuple[str, str]:
        await _seed(components)
        held = _revision(components)  # the revision a client's ETag was minted from
        assert _revision(components) == held  # a read moves nothing
        await components.entity_router.read(ref="project/9")
        assert _revision(components) == held
        await _WRITES[verb](components)
        return held, _revision(components)

    held, now = asyncio.run(scenario())
    assert now != held, f"{verb} left the revision unchanged: a cached read would answer 304 with stale data"


def test_an_external_file_edit_moves_the_revision(tmp_path: Path) -> None:
    components = init_and_build("revision-fs", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def scenario() -> tuple[str, str]:
        await components.entity_router.create(type_="note", id_="orient", title="Orient")
        service = make_fs_watcher_service(components, debounce_ms=200)
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await asyncio.sleep(0.4)  # let the watch establish
            held = _revision(components)
            note: Any = components.layout.vault_root / "Notes" / "orient.md"
            note.write_text(note.read_text(encoding="utf-8") + "\n\nEdited out of band.\n", encoding="utf-8")
            for _ in range(120):
                if _revision(components) != held:
                    break
                await asyncio.sleep(0.1)
            return held, _revision(components)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    held, now = asyncio.run(scenario())
    assert now != held, "the watcher applied an external edit without moving the revision"
