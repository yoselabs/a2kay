from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

import a2kay
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from tests._helpers import as_map
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

pytestmark = pytest.mark.net

_SAMPLE_JOB = Path(a2kay.__file__).parent / "job_samples" / "loopback_proof.py"


def test_loopback_job_writes_through_the_core_while_serve_holds_the_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    components = init_and_build("loopback-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(_SAMPLE_JOB, layout.jobs_dir / "loopback_proof.py")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    async def scenario() -> None:
        async with serve_spoke(components) as uds:
            loop = asyncio.get_running_loop()
            spawner = JobSpawner(layout, components.leases)
            result = await loop.run_in_executor(None, lambda: spawner.run("loopback-proof", spoke_url=uds))

            assert result.status == "success", result.error
            assert as_map(result.result)["title"] == "Loopback Proof"

            read = await components.entity_router.read(ref="project/777", section="*")
            assert as_map(read.fields["extra"])["proven"] is True

    asyncio.run(scenario())

    assert minted, "the spawner never minted a lease"
    assert components.leases.resolve(minted[0]) is None
