"""e2e: the on-serve FS watcher auto-reconciles an out-of-band edit (a2kay-fs-watcher).

`test_reactive_reconcile_e2e` proves that reconcile-in-process fires triggers; this
proves the *watcher* is the automatic driver — an out-of-band file edit (no a2kay
verb) is detected by `watchfiles` and reconciled without anyone calling reconcile.
We assert via the change bus: the watcher's reconcile publishes `note.updated`,
which is exactly the event a reactive job would fire on.

Real FS events + debounce, so the watcher runs with a short debounce and we poll
(bounded) for the event.
"""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import TYPE_CHECKING

from a2kay.services.history import watcher
from a2kay.services.history.commits import DirtyResult, History, commit_external_edits
from a2kay.services.history.watcher import make_fs_watcher_service
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    import pytest

    from a2kay.app import Components
    from a2kay.core.events import ChangeEvent
    from a2kay.core.writes.write_scope import WriteScope
    from a2kay.wire.models import ReconcileResult


def test_fs_watcher_reconciles_an_out_of_band_edit(tmp_path: Path) -> None:
    components = init_and_build("fs-watcher-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    seen: list[tuple[str, str, str]] = []
    components.events.subscribe(lambda e: seen.append((e.type_, e.op, e.id)))

    async def scenario() -> None:
        # A tracked note, indexed through the normal write path.
        await components.entity_router.create(type_="note", id_="orient", title="Orient")
        seen.clear()  # drop the create event; we only care about the out-of-band edit

        service = make_fs_watcher_service(components, debounce_ms=200)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await asyncio.sleep(0.4)  # let watchfiles establish the watch before we edit

            # Mutate the note's file ON DISK, out-of-band (a git-pull-like edit) —
            # no a2kay verb, so only the watcher can notice it.
            note_path = components.layout.vault_root / "Notes" / "orient.md"
            note_path.write_text(note_path.read_text(encoding="utf-8") + "\n\nEdited out of band.\n", encoding="utf-8")

            # The watcher debounces, runs reconcile, and reconcile publishes note.updated.
            for _ in range(120):
                if any(op == "updated" and id_ == "orient" for _t, op, id_ in seen):
                    break
                await asyncio.sleep(0.1)
            assert any(op == "updated" and id_ == "orient" for _t, op, id_ in seen), (
                "the fs-watcher did not reconcile the out-of-band edit into a change event"
            )
        finally:
            svc_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await svc_task

    asyncio.run(scenario())


def _spy_reconciles(components: Components, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, list[str] | None]]:
    """Record every reconcile the watcher runs: ("full", None) or ("paths", [...])."""
    calls: list[tuple[str, list[str] | None]] = []
    admin = components.admin_router
    full, scoped = admin.reconcile, admin.reconcile_paths

    async def spy_full() -> ReconcileResult:
        calls.append(("full", None))
        return await full()

    async def spy_scoped(paths: Sequence[str]) -> ReconcileResult:
        calls.append(("paths", list(paths)))
        return await scoped(paths)

    monkeypatch.setattr(admin, "reconcile", spy_full)
    monkeypatch.setattr(admin, "reconcile_paths", spy_scoped)
    return calls


def test_own_create_runs_no_reconcile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """unblock-the-loop D1: a2kay's own write is its own echo; the watcher drops it."""
    components = init_and_build("fs-watcher-own", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    calls = _spy_reconciles(components, monkeypatch)
    seen: list[str] = []
    components.events.subscribe(lambda e: seen.append(e.op))
    bursts: list[None] = []

    async def counted_commit(scope: WriteScope, history: History) -> DirtyResult:
        bursts.append(None)
        return await commit_external_edits(scope, history)

    monkeypatch.setattr(watcher, "commit_external_edits", counted_commit)

    async def scenario() -> None:
        service = make_fs_watcher_service(components, debounce_ms=200)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            # watchfiles says nothing when its watch is armed, so a fixed warm-up raced it (a2kay-ylvb's
            # faster writes lost that race): a2kay writes again until the watcher has seen one of its
            # writes, and every one of them must be dropped as its own echo.
            for n in range(20):
                await components.entity_router.create(type_="note", id_=f"mine-{n}", title=f"Mine {n}")
                await asyncio.sleep(0.5)  # past the 200 ms debounce
                if bursts:
                    break
            await asyncio.sleep(0.5)  # any late echo of the last write
        finally:
            svc_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await svc_task

    asyncio.run(scenario())
    assert bursts, "the watcher never saw the create's burst, so the filter was not exercised"
    assert calls == []
    assert seen and set(seen) == {"created"}, "the watcher published an echo of a2kay's own create"


def test_hand_edit_reconciles_only_its_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A hand edit is reconciled scoped to the edited file, never as a full-vault scan."""
    components = init_and_build("fs-watcher-scoped", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    calls = _spy_reconciles(components, monkeypatch)

    async def scenario() -> None:
        for id_ in ("one", "two"):
            await components.entity_router.create(type_="note", id_=id_, title=id_)
        service = make_fs_watcher_service(components, debounce_ms=200)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await asyncio.sleep(0.4)
            note = components.layout.vault_root / "Notes" / "one.md"
            note.write_text(note.read_text(encoding="utf-8") + "\nBy hand.\n", encoding="utf-8")
            for _ in range(120):
                if calls:
                    break
                await asyncio.sleep(0.1)
        finally:
            svc_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await svc_task

    asyncio.run(scenario())
    assert calls[0] == ("paths", ["Notes/one.md"])
    assert ("full", None) not in calls


def test_fs_watcher_service_is_inert_shape_without_edits(tmp_path: Path) -> None:
    # A watcher over a quiet vault publishes nothing (no phantom reconcile events),
    # and cancels cleanly — the on-serve service must not churn on its own.
    components = init_and_build("fs-watcher-quiet", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    seen: list[ChangeEvent] = []
    components.events.subscribe(seen.append)

    async def scenario() -> None:
        service = make_fs_watcher_service(components, debounce_ms=200)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        await asyncio.sleep(0.8)  # quiet vault, no edits
        svc_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await svc_task

    asyncio.run(scenario())
    assert seen == [], "the fs-watcher published events without any out-of-band edit"


def test_fs_watcher_reloads_a_hand_edited_kind(tmp_path: Path) -> None:
    """A `.yml` edited by hand in `.a2kay/ontology/` applies without restarting serve."""
    components = init_and_build("fs-watcher-ontology", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    note_yml = components.layout.ontology_dir / "note.yml"
    assert not any(f.name == "mood" for f in components.ontology.get("note").fields)

    async def scenario() -> None:
        service = make_fs_watcher_service(components, debounce_ms=200)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await asyncio.sleep(0.4)
            text = note_yml.read_text(encoding="utf-8").replace(
                "fields:\n", "fields:\n  - name: mood\n    type: string\n    required: false\n", 1
            )
            note_yml.write_text(text, encoding="utf-8")
            for _ in range(120):
                if any(f.name == "mood" for f in components.ontology.get("note").fields):
                    break
                await asyncio.sleep(0.1)
            assert any(f.name == "mood" for f in components.ontology.get("note").fields), "the hand edit was not reloaded"
            assert components.validation.schema_for("note") == components.ontology.get("note")
        finally:
            svc_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await svc_task

    asyncio.run(scenario())
