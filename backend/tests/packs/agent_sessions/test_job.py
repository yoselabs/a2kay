"""The archive job file: found by the job runtime, off until configured, and it archives what its config points at."""

from __future__ import annotations

import importlib.util
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.packs.agent_sessions.config import ArchiveConfig, StoreConfig
from a2kay.services.jobs.manifest import discover_all
from tests.packs.agent_sessions._tree import write_session

if TYPE_CHECKING:
    from pathlib import Path
    from types import ModuleType

_JOB = "archive-agent-sessions"

pytestmark = pytest.mark.bundled_jobs  # these tests look for the bundled job on purpose


def _module(tmp_path: Path) -> ModuleType:
    from a2kay.services.jobs import manifest  # noqa: PLC0415

    (path,) = (r.path for folder in manifest.pack_jobs_dirs() for r in manifest.discover(folder) if r.path.stem == "archive_agent_sessions")
    spec = importlib.util.spec_from_file_location("archive_job", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Ctx:
    def __init__(self, config: ArchiveConfig) -> None:
        self.config = config


def test_the_job_runtime_finds_the_pack_job(tmp_path: Path) -> None:
    (record,) = (r for r in discover_all(tmp_path / "no-vault-jobs") if r.meta is not None and r.meta.name == _JOB)

    assert record.valid
    assert record.bundled
    assert record.meta is not None
    assert record.meta.needs == ("config",)
    assert record.meta.timeout_seconds == 1800


def test_without_a_store_the_job_is_off(tmp_path: Path) -> None:
    result = _module(tmp_path).run(_Ctx(ArchiveConfig(claude_home=tmp_path / "h", state_dir=tmp_path / "s")), {})

    assert result == {"skipped": "no store configured"}


def test_with_a_store_it_archives_and_a_second_run_adds_nothing(tmp_path: Path) -> None:
    home = tmp_path / "h"
    write_session(home, "s1")
    config = ArchiveConfig(
        claude_home=home,
        desktop_dir=tmp_path / "none",
        state_dir=tmp_path / "state",
        store=StoreConfig(kind="local", path=tmp_path / "store"),
    )
    module: Any = _module(tmp_path)

    first, second = module.run(_Ctx(config), {}), module.run(_Ctx(config), {})

    assert (first["uploaded"], second["uploaded"]) == (1, 0)


def test_an_s3_store_without_its_key_is_refused_at_load() -> None:
    from pydantic import ValidationError  # noqa: PLC0415

    with pytest.raises(ValidationError, match="secret_access_key"):
        StoreConfig(kind="s3", endpoint_url="https://s3.example.invalid", bucket="acme", access_key_id="id")
