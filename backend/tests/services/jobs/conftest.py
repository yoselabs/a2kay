"""Scheduler and discovery tests build their own job directory: the package's bundled jobs stay out of it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.services.jobs import manifest

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def _no_bundled_jobs(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    empty: Path = tmp_path_factory.mktemp("no-bundled-jobs")
    monkeypatch.setattr(manifest, "bundled_jobs_dir", lambda: empty)
    monkeypatch.setattr(manifest, "pack_jobs_dirs", list)
