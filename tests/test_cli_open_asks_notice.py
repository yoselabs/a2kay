"""A verb run in this process says the owner has open asks on stderr, as an MCP result's notice does (asks)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests._cli import CliRun, run_cli

if TYPE_CHECKING:
    from pathlib import Path


def _a2kay(tmp_path: Path, *args: str) -> CliRun:
    return run_cli(*args, "--instance", "asks-notice", "--vault", str(tmp_path / "vault"), "--config", str(tmp_path / "config"))


def test_a_verb_run_here_prints_the_open_count_on_stderr_not_stdout(tmp_path: Path) -> None:
    assert _a2kay(tmp_path, "init").returncode == 0
    ask = ("entity", "create", "--type", "ask", "--title", "Which project is scan.pdf about?", "--fields", '{"asked_by": "usecase"}')
    assert _a2kay(tmp_path, *ask).returncode == 0

    done = _a2kay(tmp_path, "graph", "query", "--type", "ask")

    assert done.returncode == 0
    assert "1 open ask — intro(sections=['asks'], detail=true) lists them" in done.stderr
    assert "open ask" not in done.stdout


def test_no_open_ask_prints_no_notice(tmp_path: Path) -> None:
    assert _a2kay(tmp_path, "init").returncode == 0

    assert "open ask" not in _a2kay(tmp_path, "graph", "query", "--type", "ask").stderr
