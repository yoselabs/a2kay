from __future__ import annotations

import os
from asyncio import run
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git

import tests._vault
from a2kay.app import build_components
from a2kay.core.vault.layout import VaultLayout
from a2kay.routers.admin import AdminRouter
from a2kay.services.jobs import claims as claims_module
from a2kay.services.jobs.claims import ClaimStore
from tests.rehearsal.rig import Rig, claims_for, head

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Iterator[Rig]:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", os.environ.get("REHEARSAL_SYNC_MERGE", "records"))
    remote, seed = tmp_path / "remote.git", tmp_path / "seed"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    seed.mkdir()
    git(seed, "init", "-q", "-b", "main")
    tests._vault.init_test_vault("kay-demo", seed, tmp_path / "config-seed", plugin="numbered")
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "fictional rehearsal seed")
    monkeypatch.setenv("A2KAY_SERVER", "seed")
    initial = build_components("kay-demo", seed, tmp_path / "config-seed")
    try:
        _ = run(initial.entity_router.create(type_="org", title="Acme", fields={"country": "Baseland", "website": "https://acme.invalid"}))
    finally:
        initial.close()
    git(seed, "remote", "add", "origin", str(remote))
    git(seed, "push", "-qu", "origin", "main")
    shared = ClaimStore()
    native = getattr(request, "param", "factory") == "native"

    def injecting[**P](constructor: Callable[P, None]) -> Callable[P, None]:
        def with_claims(*args: P.args, **kwargs: P.kwargs) -> None:
            layout = kwargs["layout"]
            assert isinstance(layout, VaultLayout)
            kwargs["job_claims"] = claims_for(layout.vault_root, shared)
            constructor(*args, **kwargs)

        return with_claims

    if not native and not hasattr(claims_module, "GitClaims"):
        monkeypatch.setattr(AdminRouter, "__init__", injecting(AdminRouter.__init__))
    servers = []
    try:
        for name in ("harbor", "island"):
            vault = tmp_path / name
            git(tmp_path, "clone", "-q", str(remote), str(vault))
            monkeypatch.setenv("A2KAY_SERVER", name)
            c = build_components("kay-demo", vault, tmp_path / f"config-{name}")
            servers.append(c)
            assert c.admin_router.job_flow._server == name
            assert git(vault, "rev-parse", "@{upstream}").strip() == head(c)
        left, right = servers
        assert left.admin_router.job_flow._server != right.admin_router.job_flow._server
        assert left.layout.derived_root != right.layout.derived_root
        yield Rig(left, right, remote, head(left))
    finally:
        for c in servers:
            c.close()
