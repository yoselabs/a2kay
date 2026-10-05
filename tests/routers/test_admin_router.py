"""Tests for AdminRouter — operational verbs (audit-log spec + ADR 0022)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.core.typed_errors import InvalidArgumentError, NotFoundError
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.services.audit_middleware import AuditEmitter
from a2kay.services.audit_store import AuditEntry, AuditStore
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _setup(tmp_path: Path, *, events: ChangeEventBus | None = None) -> tuple[AdminRouter, EntityRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    audit = AuditStore.open(layout.audit_log)
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    emitter = AuditEmitter(store=audit, instance="kay-test")
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=audit, events=events)
    entity.audit = emitter
    admin.audit = emitter
    return admin, entity, layout


def test_health_reports_state(tmp_path: Path) -> None:
    admin, _, _ = _setup(tmp_path)
    health = run(admin.health())
    assert health.dot_a2kay_present is True
    # k pack = kernel's 14 kinds (10 original + register/register_item/journal/stage)
    # + k's 3 additions (scoping_doc, profile, company) = 17.
    assert health.types_registered == 20


def test_health_reports_history_not_git_identity(tmp_path: Path) -> None:
    admin, _, _ = _setup(tmp_path)
    health = run(admin.health())
    assert health.history.tracked is False
    assert health.history.state == "untracked"
    assert "git_identity" not in health.model_dump()


def test_health_shows_what_serve_last_reported(tmp_path: Path) -> None:
    import subprocess  # noqa: PLC0415

    from a2kay.services.history_sync import HistoryStatus  # noqa: PLC0415

    admin, _, layout = _setup(tmp_path)
    subprocess.run(["git", "-C", str(layout.vault_root), "init", "-q"], check=True)
    layout.history_status_path.parent.mkdir(parents=True, exist_ok=True)
    layout.history_status_path.write_text(
        HistoryStatus(state="conflict", alerts=("conflict",), conflicted=("Notes/robin.md",)).to_json(),
        encoding="utf-8",
    )

    health = run(admin.health())

    assert health.history.tracked is True
    assert health.history.state == "conflict"
    assert health.history.alerts == ["conflict"]
    assert health.history.conflicted == ["Notes/robin.md"]


def test_instance_info(tmp_path: Path) -> None:
    admin, _, _ = _setup(tmp_path)
    info = run(admin.instance_info())
    assert info.instance == "kay-test"
    assert "project" in info.types


def test_reindex_reports_counts(tmp_path: Path) -> None:
    admin, entity, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", title="P"))
    out = run(admin.reindex())
    assert out.nodes_after >= 1


def test_reconcile_surfaces_obsidian_created_file(tmp_path: Path) -> None:
    admin, _, layout = _setup(tmp_path)
    note = layout.vault_root / "Notes" / "idea.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nid: idea\ntype: note\n---\nbody\n", encoding="utf-8")
    out = run(admin.reconcile())
    assert "Notes/idea.md" in out.created


def test_reconcile_publishes_change_events_for_divergences(tmp_path: Path) -> None:
    seen: list[ChangeEvent] = []
    bus = ChangeEventBus()
    bus.subscribe(seen.append)
    admin, _, layout = _setup(tmp_path, events=bus)

    note = layout.vault_root / "Notes" / "idea.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nid: idea\ntype: note\n---\nbody\n", encoding="utf-8")
    run(admin.reconcile())

    created = [e for e in seen if e.op == "created"]
    assert any(e.type_ == "note" and e.id == "idea" and e.uri == "kay://entity/note/idea" for e in created)


def test_reconcile_without_a_bus_still_works(tmp_path: Path) -> None:
    admin, _, layout = _setup(tmp_path)  # no events bus
    note = layout.vault_root / "Notes" / "idea.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nid: idea\ntype: note\n---\nbody\n", encoding="utf-8")
    out = run(admin.reconcile())  # publishing is a no-op, reconcile still reports
    assert "Notes/idea.md" in out.created


def test_reconcile_emits_nothing_for_orphans(tmp_path: Path) -> None:
    seen: list[ChangeEvent] = []
    bus = ChangeEventBus()
    bus.subscribe(seen.append)
    admin, _, layout = _setup(tmp_path, events=bus)

    orphan = layout.vault_root / "loose" / "thing.md"
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_text("---\nid: x\n---\nbody\n", encoding="utf-8")
    run(admin.reconcile())

    assert seen == []


def test_audit_log_readback(tmp_path: Path) -> None:
    admin, entity, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", title="P"))
    rows = run(admin.audit_log(verb="entity.create"))
    assert any(r["verb"] == "entity.create" and r["result"].startswith(("ok", "warn")) for r in rows)


def test_audit_log_lists_a_time_window(tmp_path: Path) -> None:
    """audit-log "CLI lists a time window"; a naive instant is UTC."""
    admin, _, layout = _setup(tmp_path)
    store = AuditStore.open(layout.audit_log)
    day = datetime(2026, 7, 1, tzinfo=UTC)
    for hour in (9, 10, 11):
        store.append(AuditEntry(verb=f"v{hour}", args_redacted={}, result="ok", latency_ms=0, ts=day + timedelta(hours=hour)))
    store.close()
    window = run(admin.audit_log(since="2026-07-01T09:30:00Z", until="2026-07-01T10:30:00Z"))
    assert [r["verb"] for r in window] == ["v10"]
    naive = run(admin.audit_log(since="2026-07-01T10:30:00"))
    assert [r["verb"] for r in naive if r["verb"].startswith("v")] == ["v11"]
    with pytest.raises(InvalidArgumentError):
        run(admin.audit_log(until="yesterday"))


def test_profile_get_set(tmp_path: Path) -> None:
    admin, _, layout = _setup(tmp_path)
    with pytest.raises(NotFoundError):
        run(admin.profile_get())
    run(admin.profile_set(body="# Me\n\nI build things.\n", frontmatter={"title": "Robin"}))
    got = run(admin.profile_get())
    assert got.frontmatter["title"] == "Robin"
    assert "I build things" in got.body
    assert (layout.vault_root / "Profile" / "me.md").exists()


def test_export_vault_snapshots_files(tmp_path: Path) -> None:
    admin, entity, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", title="P"))
    out = run(admin.export_vault(dest=str(tmp_path / "snapshot")))
    assert out.files_copied >= 1
    assert (tmp_path / "snapshot" / "Projects" / "001-p" / "README.md").exists()
    # `.a2kay/` config is excluded from the export.
    assert not (tmp_path / "snapshot" / ".a2kay").exists()
