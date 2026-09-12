"""e2e: the REAL on-serve service runs the job runtime (serve-runs-jobs).

The existing scheduler/change-events e2es hand-build a ``JobScheduler`` and drive
``tick``/``on_change`` against a stand-in ctx — they prove the scheduler, not the
*wiring* the shipped ``serve`` invokes. This test closes that gap: it runs the
actual ``make_job_trigger_service(components)`` closure ``serve`` co-resides,
with a ``SimpleNamespace(internal_url=…)`` ctx over a live a2kay spoke (sunset
Phase 5), and fires a job **reactively** (a real ``create`` publishes a matching
``ChangeEvent``) — no wall-clock polling.

It is a differential pair on the trust gate, using identical wiring:
- trusted vault → the job fires through the real service into the single-writer core;
- untrusted vault → the same event dispatches but the spawn is refused before any
  subprocess runs, so nothing executes and the service loop stays up.

Same spoke harness (a2kay's internal FastMCP over a 0600 UDS via
``serve_spoke`` (loopback TCP) + a real subprocess job spawn) as the sibling e2es.
"""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.app import build_components
from a2kay.core.typed_errors import NotFoundError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.jobs.trust import TrustStore
from tests._spoke_rig import serve_spoke

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net

# Triggered by note.created; writes a *project* (distinct kind → no self-trigger).
_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "serve-proof", "triggers": ["note.created"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type_="project", id_="787", slug="served-proof", frontmatter={"title": "Served Proof"})\n'
    '    return {"id": "787"}\n'
)


def _setup(tmp_path: Path) -> Any:
    components = build_components("serve-jobs-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = components.layout
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "serve_proof.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    return components


async def _run_service_and_trigger(components: Any, *, settle: float) -> None:
    """Run the real registered on-serve service, publish note.created, let it settle."""
    async with serve_spoke(components) as uds:
        # The exact service the shipped `serve` co-resides — NOT a stand-in.
        service = make_job_trigger_service(components)
        svc_task = asyncio.create_task(service(SimpleNamespace(internal_url=uds, transport="http")))
        try:
            # Let the service task run its synchronous setup — build the
            # scheduler and SUBSCRIBE on_change to the bus — before we publish
            # the triggering event, else the event fires into an empty bus.
            # The service body is synchronous up to `run_forever`'s first await,
            # so one yield lets it reach the subscribe; assert it did.
            await asyncio.sleep(0.2)
            assert components.events._subscribers, "on-serve service did not subscribe to the change bus"
            # A committed write publishes note.created → the service's scheduler
            # matches the trigger and dispatches serve-proof off the loop.
            await components.entity_router.create(type_="note", slug="trigger", frontmatter={"title": "Trigger"})
            # Poll (bounded) for the reactive job's effect; the project appears
            # only if the job actually ran through the real service + spoke.
            for _ in range(int(settle / 0.02)):
                with contextlib.suppress(NotFoundError):
                    await components.entity_router.read(type_="project", id_="787")
                    return
                await asyncio.sleep(0.02)
            # Loop fell through: nothing fired. The service must still be alive
            # (a crashed run_forever would have completed the task).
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

    # The reactive job's write landed in the core, and the run recorded success.
    read = asyncio.run(components.entity_router.read(type_="project", id_="787"))
    assert read.frontmatter["title"] == "Served Proof"
    history = RunHistoryStore.open(layout.runs_db)
    row = history.last("serve-proof")
    history.close()
    assert row is not None, "the run was not recorded — the real service did not fire the job"
    assert row.status == "success", row.error


def test_untrusted_vault_runs_the_scheduler_but_executes_nothing(tmp_path: Path) -> None:
    # Identical wiring, no trust grant. The differential vs the trusted test isolates
    # the trust gate: if the job fires here it would be a security regression.
    components = _setup(tmp_path)
    layout = components.layout

    asyncio.run(_run_service_and_trigger(components, settle=2.0))

    # The job was dispatched but refused before spawning: no project, no history row.
    with contextlib.suppress(NotFoundError):
        asyncio.run(components.entity_router.read(type_="project", id_="787"))
        msg = "untrusted vault executed a job — trust gate breached"
        raise AssertionError(msg)
    history = RunHistoryStore.open(layout.runs_db)
    row = history.last("serve-proof")
    history.close()
    assert row is None, "an untrusted job left a run record — it should be refused before recording"
