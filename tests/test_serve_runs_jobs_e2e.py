"""e2e: the REAL on-serve service runs the job runtime (serve-runs-jobs).

The existing scheduler/change-events e2es hand-build a ``JobScheduler`` and drive
``tick``/``on_change`` against a ``_ServeContext`` stand-in — they prove the
scheduler, not the *wiring* the shipped ``serve`` invokes. This test closes that
gap: it runs the actual ``runtime.serve_services[0]`` (the
``make_job_trigger_service`` closure ``serve`` calls) with a2kit's real
``ServeContext(internal_uds=…)`` over a live spoke, and fires a job **reactively**
(a real ``create`` publishes a matching ``ChangeEvent``) — no wall-clock polling.

It is a differential pair on the trust gate, using identical wiring:
- trusted vault → the job fires through the real service into the single-writer core;
- untrusted vault → the same event dispatches but the spawn is refused before any
  subprocess runs, so nothing executes and the service loop stays up.

Same spoke harness (uvicorn on a short-named 0600 UDS + a real subprocess job
spawn) as the sibling e2es, already reliable in ``make check``.
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import Any

import uvicorn
from a2kit.packages.http import build_http_app
from a2kit.packages.serve import ServeContext, _make_uds_socket
from a2kit.runtime import build

from a2kay.app import app_from_components, build_components
from a2kay.core.typed_errors import NotFoundError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.trust import TrustStore

# Triggered by note.created; writes a *project* (distinct kind → no self-trigger).
_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "serve-proof", "triggers": ["note.created"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type_="project", id_="787", slug="served-proof", frontmatter={"title": "Served Proof"})\n'
    '    return {"id": "787"}\n'
)


def _setup(tmp_path: Path, monkeypatch: Any) -> tuple[Any, Any, str]:
    components = build_components("serve-jobs-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "serve_proof.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    # AF_UNIX paths are length-capped on macOS: short relative name + matching cwd.
    monkeypatch.chdir(tmp_path)
    return components, runtime, "spoke.sock"


async def _run_service_and_trigger(components: Any, runtime: Any, uds: str, *, settle: float) -> None:
    """Run the real registered on-serve service, publish note.created, let it settle."""
    spoke = build_http_app(runtime, auth_target="internal")
    sock = _make_uds_socket(uds)
    server = uvicorn.Server(uvicorn.Config(spoke, log_level="warning"))
    serve_task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with runtime:
            for _ in range(500):
                if server.started:
                    break
                await asyncio.sleep(0.01)
            assert server.started, "spoke uvicorn did not start"

            # The exact service the shipped `serve` invokes — NOT a stand-in.
            service = runtime.serve_services[0]
            svc_task = asyncio.create_task(service(ServeContext(internal_uds=uds, transport="http")))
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
    finally:
        server.should_exit = True
        await serve_task


def test_real_on_serve_service_fires_a_reactive_job_over_a_trusted_vault(tmp_path: Path, monkeypatch: Any) -> None:
    components, runtime, uds = _setup(tmp_path, monkeypatch)
    layout = components.layout
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    asyncio.run(_run_service_and_trigger(components, runtime, uds, settle=10.0))

    # The reactive job's write landed in the core, and the run recorded success.
    read = asyncio.run(components.entity_router.read(type_="project", id_="787"))
    assert read.frontmatter["title"] == "Served Proof"
    history = RunHistoryStore.open(layout.runs_db)
    row = history.last("serve-proof")
    history.close()
    assert row is not None, "the run was not recorded — the real service did not fire the job"
    assert row.status == "success", row.error


def test_untrusted_vault_runs_the_scheduler_but_executes_nothing(tmp_path: Path, monkeypatch: Any) -> None:
    # Identical wiring, no trust grant. The differential vs the trusted test isolates
    # the trust gate: if the job fires here it would be a security regression.
    components, runtime, uds = _setup(tmp_path, monkeypatch)
    layout = components.layout

    asyncio.run(_run_service_and_trigger(components, runtime, uds, settle=2.0))

    # The job was dispatched but refused before spawning: no project, no history row.
    with contextlib.suppress(NotFoundError):
        asyncio.run(components.entity_router.read(type_="project", id_="787"))
        raise AssertionError("untrusted vault executed a job — trust gate breached")
    history = RunHistoryStore.open(layout.runs_db)
    row = history.last("serve-proof")
    history.close()
    assert row is None, "an untrusted job left a run record — it should be refused before recording"
