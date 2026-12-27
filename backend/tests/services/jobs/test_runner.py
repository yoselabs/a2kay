"""Runner: trust-gated subprocess execution, end-to-end (job-runtime)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import TrustRequiredError
from a2kay.services.jobs import run_job
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV
from a2kay.services.jobs.runner import _child_env
from a2kay.services.jobs.trust import TrustStore
from tests._helpers import as_map, write_job
from tests._vault import init_plugin_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout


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
    assert not sentinel.exists()  # never executed


def test_trusted_job_creates_validated_entity(tmp_path: Path) -> None:
    layout = _layout(tmp_path, plugin="numbered")  # id-based project path → numbered plugin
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
    # The entity file was actually written through the validated path.
    assert (layout.vault_root / "Projects" / "042-from-job" / "README.md").exists()
    # The run was recorded durably: a fresh store handle (a later serve process)
    # over the same file still sees the outcome.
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
    """Only `admin run_job --max-model-calls` sets the bound, for that child; a server started with it set must not pass it to every run."""
    monkeypatch.setenv(MAX_MODEL_CALLS_ENV, "500")
    layout = _layout(tmp_path)
    assert MAX_MODEL_CALLS_ENV not in _child_env(layout, None)
    assert _child_env(layout, {MAX_MODEL_CALLS_ENV: "2"})[MAX_MODEL_CALLS_ENV] == "2"
