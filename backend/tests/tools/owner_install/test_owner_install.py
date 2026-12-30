from __future__ import annotations

import runpy
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

SCRIPT = Path(__file__).resolve().parents[4] / "tools" / "owner_install" / "owner_install.py"
ROOT = SCRIPT.parents[2]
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
    _ = _refuse_to_run(monkeypatch)
    pinned = (BACKEND / ".python-version").read_text(encoding="utf-8").strip()

    assert _run(monkeypatch, "install", "--dry-run") == 0

    _export, install = capsys.readouterr().out.splitlines()
    assert f"--python {pinned}" in install


def test_the_desktop_extra_is_the_macs_alone() -> None:
    extra = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]["desktop"]

    assert [requirement for requirement in extra if not requirement.endswith("; sys_platform == 'darwin'")] == []


def test_each_update_rebuilds_the_checkout_even_at_the_same_version_without_reinstalling_registry_dependencies(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _refuse_to_run(monkeypatch)
    lock = tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))
    local = {package["name"] for package in lock["package"] if set(package["source"]) & {"editable", "directory"}}

    for _ in range(2):
        assert _run(monkeypatch, "install", "--dry-run") == 0
        export, install = (shlex.split(line) for line in capsys.readouterr().out.splitlines())
        rebuilt = {install[i + 1] for i, flag in enumerate(install) if flag == "--reinstall-package"}

        assert rebuilt == local == {"a2kay"}
        assert not {"--reinstall", "--force-reinstall", "--refresh", "--upgrade", "--no-cache"} & set(install)
        assert install[install.index("--editable") + 1] == "./backend[desktop]"
        assert "--frozen" in export
        assert "--no-emit-project" in export
        assert export[export.index("--extra") + 1] == "desktop"
        assert install[install.index("--constraints") + 1] == export[export.index("--output-file") + 1]
    assert ran() == []
