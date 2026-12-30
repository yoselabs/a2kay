from __future__ import annotations

import contextlib
import errno
import io
import socket
import sys
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git as _git

import a2kay.app as app_mod
import a2kay.services.jobs.spoke_client as spoke_client_mod
from a2kay.app import init_vault
from a2kay.core.vault.layout import VaultLayout
from a2kay.jobsdk import main as jobsdk
from a2kay.jobsdk.ctx import JobContext, LoopbackCtx
from a2kay.services.jobs.history import JobRunResult, RunHistoryStore

if TYPE_CHECKING:
    from pathlib import Path


_JOB_SRC = "__a2kay_job__ = {'name': 'probe'}\ndef run(ctx):\n    return type(ctx).__name__\n"


@pytest.mark.parametrize("elapsed", [None, timedelta(hours=3), timedelta(hours=4)])
@pytest.mark.parametrize(
    ("error", "network"),
    [
        (socket.gaierror(-2, "Zephyr private host"), True),
        (ConnectionRefusedError(errno.ECONNREFUSED, "Zephyr"), True),
        (TimeoutError("Zephyr"), True),
        (PermissionError("Zephyr"), False),
        (RuntimeError("DNS lookup failed"), False),
    ],
)
def test_network_failure_defers_the_ask_until_four_hours(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    elapsed: timedelta | None,
    error: Exception,
    *,
    network: bool,
) -> None:
    job = _write_job(tmp_path)
    job.write_text(f"from socket import gaierror\n__a2kay_job__ = {{'name': 'probe'}}\ndef run(ctx):\n    raise {error!r}\n")
    init_vault("t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = VaultLayout.resolve("t", tmp_path / "vault", tmp_path / "config")
    now = datetime.now(UTC)
    if elapsed is not None:
        with RunHistoryStore.open(layout.runs_db) as history:
            at = now - elapsed
            history.record(JobRunResult("probe", "failed", 1, result={"network_outage": True}), started_at=at, finished_at=at)
    monkeypatch.setenv("A2KAY_INSTANCE", "t")
    monkeypatch.setenv("A2KAY_VAULT", str(layout.vault_root))
    monkeypatch.setenv("A2KAY_CONFIG", str(layout.config_root))
    monkeypatch.delenv("A2KAY_SPOKE_URL", raising=False)
    monkeypatch.delenv("A2KAY_SPOKE_TOKEN", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    captured = io.StringIO()
    with redirect_stdout(captured):
        assert jobsdk.main([str(job)]) == 1
    output = captured.getvalue()
    assert ('"network_outage": true' in output) is network
    assert ('"ask":' in output) is (not network or (elapsed is not None and elapsed >= timedelta(hours=4)))


def _write_job(tmp_path: Path) -> Path:
    job = tmp_path / "probe.py"
    job.write_text(_JOB_SRC, encoding="utf-8")
    return job


def test_loopback_mode_builds_loopbackctx_without_opening_stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job = _write_job(tmp_path)

    def _boom(*_a: object, **_k: object) -> object:
        msg = "build_components must NOT be called in loopback mode"
        raise AssertionError(msg)

    monkeypatch.setattr(app_mod, "build_components", _boom)

    captured: dict[str, object] = {}

    class _FakeSpokeClient:
        def __init__(self, url: str, token: str) -> None:
            captured["url"] = url
            captured["token"] = token

        def invoke(self, name: str, /, **kwargs: object) -> object:  # pragma: no cover
            return {}

        def close(self) -> None: ...

    monkeypatch.setattr(spoke_client_mod, "SpokeClient", _FakeSpokeClient)

    monkeypatch.setenv("A2KAY_VAULT", str(tmp_path / "vault"))
    monkeypatch.setenv("A2KAY_SPOKE_URL", "http://spoke/mcp/")
    monkeypatch.setenv("A2KAY_SPOKE_TOKEN", "lease-xyz")

    payload = jobsdk.run_job_file(job, instance="t", vault_root=tmp_path / "vault", config_root=None)

    assert payload["status"] == "success", payload
    assert payload["result"] == "LoopbackCtx"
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


@pytest.mark.parametrize("fails", [False, True])
def test_standalone_job_closes_its_app(tmp_path: Path, fails: bool) -> None:
    built: list[app_mod.Components] = []
    job = _write_job(tmp_path)
    if fails:
        job.write_text("__a2kay_job__ = {'name': 'probe'}\ndef run(ctx):\n    raise RuntimeError('job failed')\n")
    init_vault("t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    if fails:
        with app_mod.observe_components(built.append), pytest.raises(RuntimeError, match="job failed"):
            jobsdk.run_job_file(job, instance="t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    else:
        with app_mod.observe_components(built.append):
            jobsdk.run_job_file(job, instance="t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert len(built) == 1
    assert built[0].audit.closed


def test_loopbackctx_and_jobcontext_share_the_entity_surface() -> None:
    methods = {"read", "list", "create", "update", "delete", "attachment", "write_distilled", "search", "llm"}
    assert methods <= set(dir(LoopbackCtx))
    assert methods <= set(dir(JobContext))
    for retired in ("move", "write_context_overlay"):
        assert not hasattr(LoopbackCtx, retired)
        assert not hasattr(JobContext, retired)


def test_a_job_module_is_registered_while_it_loads_so_a_dataclass_in_it_can_resolve_its_annotations(tmp_path: Path) -> None:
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


@pytest.mark.parametrize("paid", [None, False, True])
@pytest.mark.parametrize("setting", ["off", "records"])
def test_direct_context_passes_paid_capability_into_verb_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, paid: bool | None, setting: str
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    (tmp_path / "vault").mkdir()
    _git(tmp_path / "vault", "init", "-q", "-b", "main")
    init_vault("t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    with contextlib.ExitStack() as resources:
        ctx = jobsdk._build_direct_ctx(
            {"name": "probe"},
            job="probe",
            instance="t",
            vault_root=tmp_path / "vault",
            config_root=tmp_path / "config",
            resources=resources,
            job_paid=paid,
        )
        ctx.create(type_="person", id_="robin", title="Robin Vale")
    trailers = _git(tmp_path / "vault", "show", "-s", "--format=%(trailers:only,unfold)")
    if setting == "records":
        assert f"A2kay-Job-Paid: {'yes' if paid else 'no'}" in trailers
    else:
        assert "A2kay-Job-Paid" not in trailers
