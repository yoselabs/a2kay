from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import NotFoundError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.jobs.trust import TrustStore
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

pytestmark = pytest.mark.net

_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "serve-proof", "triggers": ["note.created"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type_="project", id_="787", title="Served Proof", body="Made by the job.")\n'
    '    return {"id": "787"}\n'
)


def _setup(tmp_path: Path) -> Components:
    components = init_and_build("serve-jobs-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = components.layout
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "serve_proof.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    return components


async def _run_service_and_trigger(components: Components, *, settle: float) -> None:
    async with serve_spoke(components) as uds:
        service = make_job_trigger_service(components)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=uds, transport="http")))
        try:
            await asyncio.sleep(0.2)
            assert components.events._subscribers, "on-serve service did not subscribe to the change bus"
            await components.entity_router.create(type_="note", title="Trigger")
            for _ in range(int(settle / 0.02)):
                with contextlib.suppress(NotFoundError):
                    await components.entity_router.read(ref="project/787")
                    return
                await asyncio.sleep(0.02)
            assert not svc_task.done(), "the on-serve service loop died"
        finally:
            svc_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await svc_task


def test_real_on_serve_service_fires_a_reactive_job_over_a_trusted_vault(tmp_path: Path) -> None:
    components = _setup(tmp_path)
    layout = components.layout
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    asyncio.run(_run_service_and_trigger(components, settle=10.0))

    read = asyncio.run(components.entity_router.read(ref="project/787"))
    assert read.title == "Served Proof"
    history = RunHistoryStore.open(layout.runs_db)
    row = history.last("serve-proof")
    history.close()
    assert row is not None, "the run was not recorded — the real service did not fire the job"
    assert row.status == "success", row.error


def test_untrusted_vault_runs_the_scheduler_but_executes_nothing(tmp_path: Path) -> None:
    components = _setup(tmp_path)
    layout = components.layout

    asyncio.run(_run_service_and_trigger(components, settle=2.0))

    with contextlib.suppress(NotFoundError):
        asyncio.run(components.entity_router.read(ref="project/787"))
        msg = "untrusted vault executed a job — trust gate breached"
        raise AssertionError(msg)
    history = RunHistoryStore.open(layout.runs_db)
    row = history.last("serve-proof")
    history.close()
    assert row is None, "an untrusted job left a run record — it should be refused before recording"
