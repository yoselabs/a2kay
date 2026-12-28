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
        await components.entity_router.create(type_="note", id_="orient", title="Orient")
        seen.clear()

        service = make_fs_watcher_service(components, debounce_ms=200)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await asyncio.sleep(0.4)

            note_path = components.layout.vault_root / "Notes" / "orient.md"
            note_path.write_text(note_path.read_text(encoding="utf-8") + "\n\nEdited out of band.\n", encoding="utf-8")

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
            for n in range(20):
                await components.entity_router.create(type_="note", id_=f"mine-{n}", title=f"Mine {n}")
                await asyncio.sleep(0.5)
                if bursts:
                    break
            await asyncio.sleep(0.5)
        finally:
            svc_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await svc_task

    asyncio.run(scenario())
    assert bursts, "the watcher never saw the create's burst, so the filter was not exercised"
    assert calls == []
    assert seen and set(seen) == {"created"}, "the watcher published an echo of a2kay's own create"


def test_hand_edit_reconciles_only_its_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    components = init_and_build("fs-watcher-quiet", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    seen: list[ChangeEvent] = []
    components.events.subscribe(seen.append)

    async def scenario() -> None:
        service = make_fs_watcher_service(components, debounce_ms=200)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        await asyncio.sleep(0.8)
        svc_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await svc_task

    asyncio.run(scenario())
    assert seen == [], "the fs-watcher published events without any out-of-band edit"


def test_fs_watcher_reloads_a_hand_edited_kind(tmp_path: Path) -> None:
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
