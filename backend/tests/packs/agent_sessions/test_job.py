from __future__ import annotations

import importlib.util
from typing import TYPE_CHECKING

import pytest
from any_objectstore import LocalStore, Stored
from any_work import Failure, Item, Kind, State, Work

from a2kay.packs.agent_sessions import sources
from a2kay.packs.agent_sessions.archive import archive_key
from a2kay.packs.agent_sessions.config import ArchiveConfig, SourceEntry, StoreConfig
from a2kay.packs.agent_sessions.sources import UnavailableSourceError
from a2kay.services.jobs.manifest import discover_all
from a2kay.services.jobs.outages import network_failure
from tests.packs.agent_sessions._tree import write_session

if TYPE_CHECKING:
    from pathlib import Path
    from types import ModuleType

_JOB = "archive-agent-sessions"

pytestmark = pytest.mark.bundled_jobs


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
    module = _module(tmp_path)

    first, second = module.run(_Ctx(config), {}), module.run(_Ctx(config), {})

    assert (first["uploaded"], second["uploaded"]) == (1, 0)


def test_an_s3_store_without_its_key_is_refused_at_load() -> None:
    from pydantic import ValidationError  # noqa: PLC0415

    with pytest.raises(ValidationError, match="secret_access_key"):
        StoreConfig(kind="s3", endpoint_url="https://s3.example.invalid", bucket="acme", access_key_id="id")


def test_a_source_can_disappear_and_return_without_losing_queued_sessions(tmp_path: Path) -> None:
    home, remote = tmp_path / "h", tmp_path / "remote"
    write_session(home, "initial", mtime=5000)
    write_session(remote / ".claude", "remote", mtime=3000)
    write_session(remote / ".claude", "dropped", mtime=4000)
    config = ArchiveConfig(
        claude_home=home,
        desktop_dir=tmp_path / "desktop",
        codex_home=tmp_path / "codex",
        state_dir=tmp_path / "state",
        sources=[SourceEntry(path=remote)],
        batch=1,
        store=StoreConfig(kind="local", path=tmp_path / "store"),
    )
    module = _module(tmp_path)
    sessions, _ = sources.discover_all(config)
    module.run(_Ctx(config), {})
    dropped_key = archive_key(next(s for s in sessions if s.id == "dropped"))
    work = Work(config.state_dir / "work.db", config.state_dir / "leases")
    work.record(dropped_key, Failure(Kind.PERMANENT, "superseded or gone since it was queued"))
    work.enqueue([Item("missing-local@old", kind="snapshot")])
    work.record("missing-local@old", Failure(Kind.PERMANENT, "superseded or gone since it was queued"))
    work.close()
    offline = tmp_path / "offline"
    remote.rename(offline)
    write_session(home, "local", mtime=1000)
    for _ in range(2):
        with pytest.raises(UnavailableSourceError) as caught:
            module.run(_Ctx(config), {})
        assert not network_failure(caught.value)
        assert "'source_unreadable': 1" in str(caught.value)
        assert "'not_current_on_disk': 1" in str(caught.value)
    assert list((tmp_path / "store" / "sessions" / "local").glob("*.json"))
    work = Work(config.state_dir / "work.db", config.state_dir / "leases")
    row = work.state(archive_key(next(s for s in sessions if s.id == "remote")))
    assert row is not None
    assert (row.state, row.attempts) == (State.PENDING, 0)
    work.close()
    offline.rename(remote)
    config.batch = 2
    returned = module.run(_Ctx(config), {})
    assert (returned["uploaded"], returned["recovered"], returned["recovery_left"]) == (2, 1, {"not_current_on_disk": 1})
    assert module.run(_Ctx(config), {})["built"] == 0


def test_unavailable_sources_warn_even_when_readable_archives_have_a_network_outage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "h"
    for index in range(5):
        write_session(home, str(index))
    config = ArchiveConfig(
        claude_home=home,
        desktop_dir=tmp_path / "desktop",
        codex_home=tmp_path / "codex",
        state_dir=tmp_path / "state",
        sources=[SourceEntry(path=tmp_path / "missing")],
        store=StoreConfig(kind="local", path=tmp_path / "store"),
    )

    def refuse(*_args: object, **_kwargs: object) -> Stored:
        message = "fictional endpoint"
        raise ConnectionRefusedError(message)

    monkeypatch.setattr(LocalStore, "put", refuse)
    for _ in range(2):
        with pytest.raises(UnavailableSourceError) as caught:
            _module(tmp_path).run(_Ctx(config), {})
        assert not network_failure(caught.value)
