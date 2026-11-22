"""scripts/frozen_reinstall.py: the archive gate's disposable, lock-pinned reinstall (a2kay-p0h0.100)."""

from __future__ import annotations

import runpy
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "frozen_reinstall.py"
ROOT = SCRIPT.parents[1]
LOCK = '[[package]]\nname = "left-pad"\nversion = "1.2.3"\n'


def _module() -> dict[str, object]:
    return runpy.run_path(str(SCRIPT), run_name="frozen_reinstall")


def _archive(tmp_path: Path) -> Path:
    """A tree as `git archive` leaves it: sources and a lock, no .git."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text(LOCK, encoding="utf-8")
    (tmp_path / ".python-version").write_text("3.12\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src").joinpath("a2kay").symlink_to(ROOT / "src" / "a2kay")
    return tmp_path


def test_dry_run_builds_a_disposable_venv_and_never_touches_the_owner_tool(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    root = _archive(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--root", str(root), "--dry-run"])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert exited.value.code == 0
    out = capsys.readouterr().out
    assert "uv export --frozen" in out
    assert "uv venv" in out
    assert "a2kay-frozen-" in out
    assert "ui_root" in out  # the installed build must find the UI it serves
    assert "uv tool" not in out
    assert "install-owner" not in out


def test_a_stale_install_is_caught_and_a_matching_one_passes(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    verdict = _module()["verdict"]
    assert callable(verdict)
    ok, summary = verdict(root, {"left-pad": "1.2.3"})
    assert ok
    assert "matches uv.lock" in summary
    ok, summary = verdict(root, {"left-pad": "1.0.0"})
    assert not ok
    assert "left-pad 1.0.0 installed, 1.2.3 locked" in summary


def test_help_prints_usage_and_an_unknown_flag_is_refused_and_nothing_installs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **_k: ran.append(a))
    for argv, code in ((["--help"], 0), (["--bogus"], 2)):
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), *argv])
        with pytest.raises(SystemExit) as exited:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        assert exited.value.code == code
    assert "usage: frozen_reinstall.py" in capsys.readouterr().out
    assert ran == []
