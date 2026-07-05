"""e2e: a job spawned under a live serve writes back over the spoke — no lock conflict.

The keystone proof of a2kay-job-loopback. The parent process holds the
single-writer DuckDB open (``build_components`` + a held runtime); a real sample
job is spawned through ``JobSpawner`` with the spoke coordinates; its ``ctx``
create/read/update all funnel back through the one core over the ``0600`` UDS.

If the subprocess had opened its own store read-write, the create would
lock-conflict and fail — so success *while the parent holds the DB* is the proof
the conflict is gone. We also assert the parent sees the job's write and the
lease was revoked after the run.

a2kay uses ``asyncio.run`` (no pytest-asyncio); the spawner is blocking, so it
runs in an executor thread while the event loop keeps serving the spoke.
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any

import uvicorn
from a2kit.packages.http import build_http_app
from a2kit.packages.serve import _make_uds_socket
from a2kit.runtime import build

import a2kay
from a2kay.app import app_from_components, build_components
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore

_SAMPLE_JOB = Path(a2kay.__file__).parent / "services" / "jobs" / "samples" / "loopback_proof.py"


def test_loopback_job_writes_through_the_core_while_serve_holds_the_db(tmp_path: Path, monkeypatch: Any) -> None:
    components = build_components("loopback-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout

    # Drop the real sample job into the vault and trust it.
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(_SAMPLE_JOB, layout.jobs_dir / "loopback_proof.py")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    # Capture the lease the spawner mints, to assert it is revoked afterward.
    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    # AF_UNIX paths are length-capped on macOS; use a short relative name and run
    # the child from the same cwd so it resolves the same socket.
    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"

    async def scenario() -> None:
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

                # Run the blocking spawner off the loop so the spoke keeps serving.
                loop = asyncio.get_running_loop()
                spawner = JobSpawner(layout, components.leases)
                result = await loop.run_in_executor(None, lambda: spawner.run("loopback-proof", spoke_uds=uds))

                assert result.status == "success", result.error
                assert result.result["title"] == "Loopback Proof"

                # The parent — same single-writer store — sees the job's writes.
                read = await components.entity_router.read(entity_type="project", id="777")
                assert read.frontmatter["proven"] is True
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())

    # The lease was minted for the run and no longer resolves (revoked on exit).
    assert minted, "the spawner never minted a lease"
    assert components.leases.resolve(minted[0]) is None
