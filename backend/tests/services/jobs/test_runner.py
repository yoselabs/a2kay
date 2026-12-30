from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_proc.run import Outcome

from a2kay.core.typed_errors import TrustRequiredError
from a2kay.services.jobs import run_job, runner
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import JobMeta, JobRecord
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV
from a2kay.services.jobs.runner import _child_env
from a2kay.services.jobs.trust import TrustStore
from tests._helpers import as_map, write_job
from tests._vault import init_plugin_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout


def test_child_network_classification_survives_the_process_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def execute(*_args: object, **_kwargs: object) -> Outcome:
        return Outcome(
            result={"status": "failed", "network_outage": True, "error": "private endpoint", "traceback": "private trace"},
            returncode=1,
            stderr="",
            duration_ms=1,
            timed_out=False,
        )

    monkeypatch.setattr("any_proc.run.call", execute)
    record = JobRecord(path=tmp_path / "probe.py", meta=JobMeta(name="probe"), valid=True)
    result = runner.execute_job_subprocess(record, "probe", {})
    assert result.status == "failed"
    assert as_map(result.result)["network_outage"] is True
    assert as_map(result.result)["traceback"] == "private trace"


@pytest.mark.parametrize("status", ["failed", "timed-out", "success"])
def test_a_child_retains_its_complete_stderr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    stderr = "Zephyr confidential diagnostic\n" + "fictional trace\n" * 300

    def execute(*_args: object, **_kwargs: object) -> Outcome:
        return Outcome(
            result={"status": "success", "result": {"counted": 1}} if status == "success" else None,
            returncode=0 if status == "success" else 1,
            stderr=stderr,
            duration_ms=1,
            timed_out=status == "timed-out",
        )

    monkeypatch.setattr("any_proc.run.call", execute)
    record = JobRecord(path=tmp_path / "probe.py", meta=JobMeta(name="probe"), valid=True)
    result = runner.execute_job_subprocess(record, "probe", {})
    assert result.status == status
    if status == "failed":
        assert result.error is not None
        assert stderr.strip() in result.error
    else:
        assert as_map(result.result)["stderr"] == stderr


def test_a_launch_failure_keeps_its_job_identity_for_safe_server_logging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def execute(*_args: object, **_kwargs: object) -> Outcome:
        message = "Zephyr confidential launch failure"
        raise RuntimeError(message)

    monkeypatch.setattr("any_proc.run.call", execute)
    record = JobRecord(path=tmp_path / "probe.py", meta=JobMeta(name="probe"), valid=True)
    with pytest.raises(RuntimeError, match="Zephyr confidential launch failure") as refused:
        runner.execute_job_subprocess(record, "probe", {})
    assert getattr(refused.value, "a2kay_job", None) == "probe"


def _layout(tmp_path: Path, plugin: str | None = None) -> VaultLayout:
    return init_plugin_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin=plugin)


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


def test_untrusted_vault_is_refused_without_exec(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "RAN"
    write_job(
        layout,
        "mkproj",
        f"from pathlib import Path\n__a2kay_job__ = {{'name': 'mkproj'}}\n"
        f"def run(ctx):\n    Path({str(sentinel)!r}).write_text('x')\n    return 1\n",
    )
    with pytest.raises(TrustRequiredError):
        run_job(layout, "mkproj")
    assert not sentinel.exists()


def test_trusted_job_creates_validated_entity(tmp_path: Path) -> None:
    layout = _layout(tmp_path, plugin="numbered")
    write_job(
        layout,
        "mkproj",
        "__a2kay_job__ = {'name': 'mkproj', 'timeout_seconds': 60}\n"
        "def run(ctx):\n"
        "    r = ctx.create(type_='project', id_='42', title='From Job', body='Made by the job.')\n"
        "    return {'ref': r.ref}\n",
    )
    _trust(layout)
    result = run_job(layout, "mkproj")
    assert result.status == "success", result.error
    assert as_map(result.result)["ref"] == "project/42"
    assert (layout.vault_root / "Projects" / "042-from-job" / "README.md").exists()
    store = RunHistoryStore.open(layout.runs_db)
    row = store.last("mkproj")
    assert row is not None
    assert row.status == "success"
    assert row.duration_ms >= 0
    store.close()


def test_timeout_kills_and_reports(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    write_job(
        layout,
        "slow",
        "__a2kay_job__ = {'name': 'slow', 'timeout_seconds': 1}\ndef run(ctx):\n    import time\n    time.sleep(30)\n",
    )
    _trust(layout)
    result = run_job(layout, "slow")
    assert result.status == "timed-out"


def test_raising_job_reports_failure(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    write_job(
        layout,
        "boom",
        "__a2kay_job__ = {'name': 'boom', 'timeout_seconds': 60}\ndef run(ctx):\n    raise ValueError('kaboom')\n",
    )
    _trust(layout)
    result = run_job(layout, "boom")
    assert result.status == "failed"
    assert "kaboom" in (result.error or "")


def test_a_run_never_inherits_a_model_call_bound_from_the_servers_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MAX_MODEL_CALLS_ENV, "500")
    layout = _layout(tmp_path)
    assert MAX_MODEL_CALLS_ENV not in _child_env(layout, None)
    assert _child_env(layout, {MAX_MODEL_CALLS_ENV: "2"})[MAX_MODEL_CALLS_ENV] == "2"
