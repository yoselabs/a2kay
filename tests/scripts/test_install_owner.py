"""scripts/install_owner.py: the owner's uv tool install at the versions uv.lock pins (a2kay-spf5)."""

from __future__ import annotations

import runpy
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install_owner.py"


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *argv])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    return int(exited.value.code or 0)


def _refuse_to_run(monkeypatch: pytest.MonkeyPatch) -> Callable[[], list[object]]:
    ran: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **_k: ran.append(a))
    return lambda: ran


def test_help_prints_usage_and_an_unknown_flag_is_refused_and_nothing_installs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _refuse_to_run(monkeypatch)
    assert _run(monkeypatch, "--help") == 0
    assert "usage: install_owner.py" in capsys.readouterr().out
    assert _run(monkeypatch, "--bogus") == 2
    assert ran() == []


def test_dry_run_prints_the_export_and_the_install_that_takes_it_as_constraints(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _refuse_to_run(monkeypatch)

    assert _run(monkeypatch, "--dry-run") == 0

    export, install = capsys.readouterr().out.splitlines()
    assert export.startswith("uv export --frozen")
    assert "--extra desktop" in export
    assert install.startswith("uv tool install")
    constraints = export.rsplit(" ", 1)[1]
    assert f"--constraints {constraints}" in install
    assert ran() == []
