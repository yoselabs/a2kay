"""tools/owner_install/owner_install.py: the owner's uv tool install and the archive gate's frozen reinstall,
both at the versions uv.lock pins (a2kay-spf5, a2kay-p0h0.100)."""

from __future__ import annotations

import plistlib
import runpy
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

SCRIPT = Path(__file__).resolve().parents[4] / "tools" / "owner_install" / "owner_install.py"
ROOT = SCRIPT.parents[2]  # the repo
BACKEND = ROOT / "backend"
LOCK = '[[package]]\nname = "left-pad"\nversion = "1.2.3"\n'


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *argv])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    return int(exited.value.code or 0)


def _refuse_to_run(monkeypatch: pytest.MonkeyPatch) -> Callable[[], list[object]]:
    ran: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **_k: ran.append(a))
    return lambda: ran


def _archive(tmp_path: Path) -> Path:
    """A tree as `git archive` leaves it: sources and a lock, no .git."""
    project = tmp_path / "backend"
    (project / "src").mkdir(parents=True)
    (project / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (project / "uv.lock").write_text(LOCK, encoding="utf-8")
    (project / ".python-version").write_text("3.12\n", encoding="utf-8")
    (project / "src").joinpath("a2kay").symlink_to(BACKEND / "src" / "a2kay")
    return tmp_path


@pytest.mark.parametrize("command", [[], ["install"], ["verify"]])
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


def test_verify_dry_run_builds_a_disposable_venv_and_never_touches_the_owner_tool(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    ran = _refuse_to_run(monkeypatch)
    assert _run(monkeypatch, "verify", "--root", str(_archive(tmp_path)), "--dry-run") == 0
    out = capsys.readouterr().out
    assert "uv export --project backend --frozen" in out
    assert "build_static.py" in out  # the archive holds no copy of the UI: the build makes it before the wheel is installed
    assert "uv venv" in out
    assert "a2kay-frozen-" in out
    assert "ui_root" in out  # the installed build must find the UI it serves
    assert "uv tool" not in out
    assert "install-owner" not in out
    assert ran() == []


def test_a_stale_install_is_caught_and_a_matching_one_passes(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    verdict = runpy.run_path(str(SCRIPT), run_name="owner_install")["verdict"]
    assert callable(verdict)
    ok, summary = verdict(root, {"left-pad": "1.2.3"})
    assert ok
    assert "matches uv.lock" in summary
    ok, summary = verdict(root, {"left-pad": "1.0.0"})
    assert not ok
    assert "left-pad 1.0.0 installed, 1.2.3 locked" in summary


def _plist(agents: Path, vault: str | None) -> None:
    """The login item's plist as `login_item.install` writes it: the vault in its environment."""
    agents.mkdir(parents=True, exist_ok=True)
    environment = {"PATH": "/usr/bin"} | ({"A2KAY_VAULT": vault} if vault is not None else {})
    (agents / "dev.a2kay.menubar.plist").write_bytes(plistlib.dumps({"Label": "dev.a2kay.menubar", "EnvironmentVariables": environment}))


def test_vault_is_the_environment_vault_when_set(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    _plist(tmp_path, "/from/plist")
    monkeypatch.setenv("A2KAY_VAULT", "/from/env")
    assert _run(monkeypatch, "vault", "--agents-dir", str(tmp_path)) == 0
    assert capsys.readouterr().out.strip() == "/from/env"


def test_vault_is_the_login_items_own_setting_when_the_environment_has_none(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    _plist(tmp_path, "/from/plist")
    monkeypatch.delenv("A2KAY_VAULT", raising=False)
    assert _run(monkeypatch, "vault", "--agents-dir", str(tmp_path)) == 0
    assert capsys.readouterr().out.strip() == "/from/plist"


@pytest.mark.parametrize("plist_vault", [None, ""])
def test_vault_names_what_is_missing_when_neither_source_knows_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, plist_vault: str | None
) -> None:
    monkeypatch.delenv("A2KAY_VAULT", raising=False)
    assert _run(monkeypatch, "vault", "--agents-dir", str(tmp_path)) == 1  # no plist at all
    assert "dev.a2kay.menubar.plist" in capsys.readouterr().err
    _plist(tmp_path, plist_vault)
    assert _run(monkeypatch, "vault", "--agents-dir", str(tmp_path)) == 1  # a plist without a vault
    assert "A2KAY_VAULT" in capsys.readouterr().err
