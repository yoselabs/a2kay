"""tools/owner_install/owner_install.py: the owner's uv tool install at the versions uv.lock pins (a2kay-spf5)."""

from __future__ import annotations

import runpy
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

SCRIPT = Path(__file__).resolve().parents[4] / "tools" / "owner_install" / "owner_install.py"
ROOT = SCRIPT.parents[2]  # the repo
BACKEND = ROOT / "backend"


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *argv])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    return int(exited.value.code or 0)


def _refuse_to_run(monkeypatch: pytest.MonkeyPatch) -> Callable[[], list[object]]:
    ran: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **_k: ran.append(a))
    return lambda: ran


@pytest.mark.parametrize("command", [[], ["install"]])
def test_help_prints_usage_and_an_unknown_flag_is_refused_and_nothing_installs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    ran = _refuse_to_run(monkeypatch)
    assert _run(monkeypatch, *command, "--help") == 0
    assert "usage: owner_install.py" in capsys.readouterr().out
    assert _run(monkeypatch, *command, "--bogus") == 2
    assert ran() == []


def test_install_dry_run_prints_the_export_and_the_install_that_takes_it_as_constraints(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _refuse_to_run(monkeypatch)

    assert _run(monkeypatch, "install", "--dry-run") == 0

    export, install = capsys.readouterr().out.splitlines()
    assert export.startswith("uv export --project backend --frozen")
    assert "--extra desktop" in export
    assert install.startswith("uv tool install")
    constraints = export.rsplit(" ", 1)[1]
    assert f"--constraints {constraints}" in install
    assert ran() == []


def test_the_install_runs_on_the_python_the_gate_pins(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The gate tested 3.12 while the owner's tool ran on Homebrew's 3.14, where an untested loader path broke
    every job that declares a dataclass (2026-11-10): one interpreter, the one in .python-version."""
    _ = _refuse_to_run(monkeypatch)
    pinned = (BACKEND / ".python-version").read_text(encoding="utf-8").strip()

    assert _run(monkeypatch, "install", "--dry-run") == 0

    _export, install = capsys.readouterr().out.splitlines()
    assert f"--python {pinned}" in install


def test_the_desktop_extra_is_the_macs_alone() -> None:
    """``install`` always asks for ``[desktop]``: rumps builds on macOS only, so another machine's install must skip it."""
    extra = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]["desktop"]

    assert [requirement for requirement in extra if not requirement.endswith("; sys_platform == 'darwin'")] == []
