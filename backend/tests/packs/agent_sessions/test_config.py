"""The archive job's settings: the ``sources`` key takes a bare path or a table, from the file and from ``A2KAY_ARCHIVE_*``."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.config import ArchiveConfig, SourceEntry

if TYPE_CHECKING:
    import pytest


def test_a_source_is_a_bare_path_or_a_table() -> None:
    config = ArchiveConfig(sources=["~/vm/home/robin", {"path": "/mnt/old/.claude", "name": "old-laptop", "allow_empty": True}])

    assert config.sources == [
        SourceEntry(path=Path.home() / "vm" / "home" / "robin"),
        SourceEntry(path=Path("/mnt/old/.claude"), name="old-laptop", allow_empty=True),
    ]


def test_sources_come_from_the_environment_as_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KAY_ARCHIVE_SOURCES", '["/mnt/vm", {"path": "/mnt/old", "name": "old"}]')

    config = ArchiveConfig()

    assert [(s.path, s.name) for s in config.sources] == [(Path("/mnt/vm"), None), (Path("/mnt/old"), "old")]


def test_no_sources_is_this_machine_alone() -> None:
    assert ArchiveConfig().sources == []
