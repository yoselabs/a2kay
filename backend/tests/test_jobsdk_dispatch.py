"""jobsdk dual-mode dispatch: Direct in-process vs Loopback over the spoke.

The subprocess harness picks its ``ctx`` from the environment. Under a live
serve the spawner sets ``A2KAY_SPOKE_URL`` / ``A2KAY_SPOKE_TOKEN`` and the
harness MUST build a ``LoopbackCtx`` WITHOUT opening the stores (no
``build_components``) — otherwise a second read-write DuckDB open lock-conflicts
with the core. With those vars absent (standalone ``admin run_job``) it keeps the
existing in-process ``DirectCtx``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import a2kay.app as app_mod
import a2kay.services.jobs.spoke_client as spoke_client_mod
from a2kay.app import init_vault
from a2kay.jobsdk import main as jobsdk
from a2kay.jobsdk.ctx import JobContext, LoopbackCtx

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

_JOB_SRC = "__a2kay_job__ = {'name': 'probe'}\ndef run(ctx):\n    return type(ctx).__name__\n"


def _write_job(tmp_path: Path) -> Path:
    job = tmp_path / "probe.py"
    job.write_text(_JOB_SRC, encoding="utf-8")
    return job


def test_loopback_mode_builds_loopbackctx_without_opening_stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job = _write_job(tmp_path)

    # Fail loudly if the harness ever opens the stores in loopback mode.
    def _boom(*_a: object, **_k: object) -> object:
        msg = "build_components must NOT be called in loopback mode"
        raise AssertionError(msg)

    monkeypatch.setattr(app_mod, "build_components", _boom)

    captured: dict[str, object] = {}

    class _FakeSpokeClient:
        def __init__(self, url: str, token: str) -> None:
            captured["url"] = url
            captured["token"] = token

        def invoke(self, name: str, /, **kwargs: object) -> object:  # pragma: no cover - not exercised here
            return {}

        def close(self) -> None: ...

    # The loopback ctx now builds a SpokeClient (was a2kit.spoke.client); patch
    # the symbol where jobsdk imports it (lazily, inside _build_loopback_ctx).
    monkeypatch.setattr(spoke_client_mod, "SpokeClient", _FakeSpokeClient)

    monkeypatch.setenv("A2KAY_VAULT", str(tmp_path / "vault"))
    monkeypatch.setenv("A2KAY_SPOKE_URL", "http://spoke/mcp/")
    monkeypatch.setenv("A2KAY_SPOKE_TOKEN", "lease-xyz")

    payload = jobsdk.run_job_file(job, instance="t", vault_root=tmp_path / "vault", config_root=None)

    assert payload["status"] == "success", payload
    assert payload["result"] == "LoopbackCtx"  # the ctx was LoopbackCtx, not DirectCtx
    assert captured == {"url": "http://spoke/mcp/", "token": "lease-xyz"}


def test_standalone_mode_builds_directctx_in_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job = _write_job(tmp_path)
    monkeypatch.delenv("A2KAY_SPOKE_URL", raising=False)
    monkeypatch.delenv("A2KAY_SPOKE_TOKEN", raising=False)
    init_vault("t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    payload = jobsdk.run_job_file(job, instance="t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    assert payload["status"] == "success", payload
    assert payload["result"] == "DirectCtx" or payload["result"] == JobContext.__name__
    assert payload["result"] in {"JobContext", "DirectCtx"}


def test_loopbackctx_and_jobcontext_share_the_entity_surface() -> None:
    # Cheap guard: both ctx types expose the same class-level job-facing methods
    # (``graph`` is an instance attr, set in __init__, so it is checked separately).
    methods = {"read", "list", "create", "update", "delete", "attachment", "write_distilled", "search", "llm"}
    assert methods <= set(dir(LoopbackCtx))
    assert methods <= set(dir(JobContext))
    # Retired by mcp-wire-v2: a reparent is `update(parent=)`, the context overlay is gone.
    for retired in ("move", "write_context_overlay"):
        assert not hasattr(LoopbackCtx, retired)
        assert not hasattr(JobContext, retired)


def test_a_job_module_is_registered_while_it_loads_so_a_dataclass_in_it_can_resolve_its_annotations(tmp_path: Path) -> None:
    """Python 3.14's @dataclass reads sys.modules[cls.__module__].__dict__; match-evidence declares dataclasses and
    failed to load 16,991 times on 2026-11-10 (and its failure ask re-triggered it each time)."""
    job = tmp_path / "dc_probe.py"
    job.write_text(
        "from __future__ import annotations\n"
        "import sys\n"
        "from dataclasses import dataclass\n"
        "__a2kay_job__ = {'name': 'dc-probe'}\n"
        "@dataclass(frozen=True)\n"
        "class Row:\n"
        "    uri: str\n"
        "REGISTERED = sys.modules.get(__name__) is not None\n"
        "def run(ctx):\n    return REGISTERED\n",
        encoding="utf-8",
    )
    module = jobsdk._load_job_module(job)
    assert module.REGISTERED is True
