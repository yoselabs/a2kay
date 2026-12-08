"""The suite's own session setup (`tests/conftest.py`)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest


def test_each_checkout_runs_in_its_own_temp_root(tmp_path_factory: pytest.TempPathFactory) -> None:
    # Pytest keeps the newest three `pytest-N` folders under `/tmp/pytest-of-<user>` and deletes the rest when a
    # session starts. Several checkouts running the suite at once (parallel worktrees, sessions) each delete the
    # others' live folders: tests lost their temp dir ("could not create numbered dir") and some hung for an hour.
    # A root per checkout means one run only ever cleans its own history. The root is the conftest's
    # `a2kay-pytest-<hash>`, or the one the gate gives each run (blueprint's `test` step sets PYTEST_DEBUG_TEMPROOT);
    # either way it is never the system temp dir that every checkout shares.
    owner = next(p for p in tmp_path_factory.getbasetemp().parents if p.name.startswith("pytest-of-"))
    assert owner.parent != Path(tempfile.gettempdir())
