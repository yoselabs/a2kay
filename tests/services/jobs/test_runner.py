"""Runner: trust-gated subprocess execution, end-to-end (job-runtime)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import TrustRequiredError
from a2kay.services.jobs import run_job
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def _write_job(layout: VaultLayout, name: str, src: str) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / f"{name}.py").write_text(src, encoding="utf-8")


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


def test_untrusted_vault_is_refused_without_exec(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "RAN"
    _write_job(
        layout,
        "mkproj",
        f"from pathlib import Path\n__a2kay_job__ = {{'name': 'mkproj'}}\n"
        f"def run(ctx):\n    Path({str(sentinel)!r}).write_text('x')\n    return 1\n",
    )
    with pytest.raises(TrustRequiredError):
        run_job(layout, "mkproj")
    assert not sentinel.exists()  # never executed


def test_trusted_job_creates_validated_entity(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")  # id-based project path → K pack
    _write_job(
        layout,
        "mkproj",
        "__a2kay_job__ = {'name': 'mkproj', 'timeout_seconds': 60}\n"
        "def run(ctx):\n"
        "    r = ctx.create(type_='project', id_='42', slug='from-job', frontmatter={'title': 'From Job'})\n"
        "    return {'uri': r.uri}\n",
    )
    _trust(layout)
    result = run_job(layout, "mkproj")
    assert result.status == "success", result.error
    assert result.result["uri"].endswith("project/42")
    # The entity file was actually written through the validated path.
    assert (layout.vault_root / "Projects" / "42-from-job" / "README.md").exists()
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
    _write_job(
        layout,
        "slow",
        "__a2kay_job__ = {'name': 'slow', 'timeout_seconds': 1}\ndef run(ctx):\n    import time\n    time.sleep(30)\n",
    )
    _trust(layout)
    result = run_job(layout, "slow")
    assert result.status == "timed-out"


def test_raising_job_reports_failure(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(
        layout,
        "boom",
        "__a2kay_job__ = {'name': 'boom', 'timeout_seconds': 60}\ndef run(ctx):\n    raise ValueError('kaboom')\n",
    )
    _trust(layout)
    result = run_job(layout, "boom")
    assert result.status == "failed"
    assert "kaboom" in (result.error or "")
