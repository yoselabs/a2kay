"""A job declares the kinds it needs (ADR 0037): missing one, it is skipped and reported,
never started to fail mid-run."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import JobMeta, discover, missing_kinds
from a2kay.services.jobs.runner import resolve_trusted_record
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.triggers import jobs_for_event
from a2kay.services.jobs.trust import TrustStore
from tests.services.jobs.test_scheduler import _T0, _change, _layout, _StubSpawner

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _job(layout: VaultLayout, name: str, **meta: object) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    body = {"name": name, **meta}
    (layout.jobs_dir / f"{name}.py").write_text(f"__a2kay_job__ = {body!r}\ndef run(ctx):\n    return 1\n", encoding="utf-8")


def test_kinds_are_read_totally() -> None:
    assert JobMeta.model_validate({"name": "j", "kinds": "note"}).kinds == ("note",)
    assert JobMeta.model_validate({"name": "j", "kinds": ["note", "source"]}).kinds == ("note", "source")
    assert JobMeta.model_validate({"name": "j", "kinds": 5}).kinds == ()


def test_missing_kinds_names_what_is_absent() -> None:
    meta = JobMeta.model_validate({"name": "j", "kinds": ["note", "source"]})
    assert missing_kinds(meta, {"note", "profile"}) == ("source",)
    assert missing_kinds(meta, {"note", "source"}) == ()


def test_a_trigger_does_not_fire_a_job_whose_kind_is_missing(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _job(layout, "needs-note", triggers=["project.created"], kinds=["note"])
    _job(layout, "plain", triggers=["project.created"])
    records = discover(layout.jobs_dir)
    assert jobs_for_event(records, _change(), registered={"project"}) == ["plain"]
    assert sorted(jobs_for_event(records, _change(), registered={"project", "note"})) == ["needs-note", "plain"]


def test_the_scheduler_skips_a_job_whose_kind_is_missing(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _job(layout, "needs-note", schedule="30s", kinds=["note"])
    _job(layout, "plain", schedule="30s")
    history = RunHistoryStore.open(layout.runs_db)
    spawner = _StubSpawner()

    async def go() -> None:
        sched = JobScheduler(
            layout=layout, spawner=spawner, history=history, spoke_url="http://spoke/mcp/", now=lambda: _T0, registered=lambda: {"project"}
        )
        await sched.tick()
        await sched.drain()

    asyncio.run(go())
    assert [c[0] for c in spawner.calls] == ["plain"]
    history.close()


def test_running_a_job_whose_kind_is_missing_is_refused(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _job(layout, "needs-note", kinds=["note"])
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)
    with pytest.raises(A2KayError) as exc:
        resolve_trusted_record(layout, "needs-note", registered={"profile"})
    assert exc.value.code == "job_invalid"
    assert exc.value.details == {"check": "job_kinds_missing", "job": "needs-note", "missing": ["note"]}


def test_validate_vault_reports_a_job_whose_kind_is_missing(tmp_path: Path) -> None:
    from a2kay.routers.graph import GraphRouter  # noqa: PLC0415
    from a2kay.services.validation import ValidationService  # noqa: PLC0415
    from tests._helpers import run  # noqa: PLC0415
    from tests.conftest import build_vault  # noqa: PLC0415

    v = build_vault(tmp_path, pack="none")
    _job(v.layout, "needs-note", kinds=["note"])
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    graph = GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root, jobs_dir=v.layout.jobs_dir)
    rows = [r for r in run(graph.validate_vault()).schema_findings if r.check == "job_kinds_missing"]
    assert len(rows) == 1
    assert rows[0].severity == "info"
    assert "note" in rows[0].reason
