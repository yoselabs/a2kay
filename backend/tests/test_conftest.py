from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest


def test_each_checkout_runs_in_its_own_temp_root(tmp_path_factory: pytest.TempPathFactory) -> None:
    owner = next(p for p in tmp_path_factory.getbasetemp().parents if p.name.startswith("pytest-of-"))
    assert owner.parent != Path(tempfile.gettempdir())
