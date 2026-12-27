"""The owner-bridge CLI helpers: ``a2kay status`` and ``a2kay owner-update``.

``owner-update`` parses its flags and reports why it stopped.

``status`` is the human-facing diagnostic that turns a down server (which Claude Code shows as an
opaque ``-32000``) into a legible "start a2kay first" with the exact command.
"""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from a2kay import __main__ as cli
from a2kay.__main__ import _run_owner_login_item, _run_status
from a2kay.cli.run_update import run_owner_update
from a2kay.owner import update


def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Point config-home + cwd at a throwaway tree so no real state is touched."""
    monkeypatch.setenv("A2KAY_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)


def test_status_reports_no_server_with_start_instruction(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolate(monkeypatch, tmp_path)
    # An almost-certainly-free port ⇒ nothing is listening ⇒ the legible down state.
    with pytest.raises(SystemExit) as exc:
        _run_status(["status", "--port", "8919"])
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "no server reachable" in err
    assert "a2kay serve --transport http" in err  # the exact command to fix it


def test_status_reads_the_vault_named_by_vault_not_the_current_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """a2kay-6x01.31: `status --vault X` from another folder reports X's format, with the flag either side of the verb."""
    from a2kay.core.vault.vault_format import VAULT_FORMAT  # noqa: PLC0415
    from tests._cli import run_cli  # noqa: PLC0415

    _isolate(monkeypatch, tmp_path)
    vault = tmp_path / "elsewhere"
    vault.mkdir()
    assert run_cli("init", "--vault", str(vault)).returncode == 0
    capsys.readouterr()
    for argv in (["status", "--vault", str(vault), "--port", "8919"], ["--vault", str(vault), "status", "--port", "8919"]):
        with pytest.raises(SystemExit):
            _run_status(argv)
        out = capsys.readouterr().out
        assert f"vault format {VAULT_FORMAT}, this a2kay reads" in out
    with pytest.raises(SystemExit):
        _run_status(["status", "--port", "8919"])
    assert "vault format not recorded" in capsys.readouterr().out


def test_status_gives_up_on_a_server_that_accepts_and_never_answers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A server held at a startup stage hung `a2kay status` forever and, with it, a gate run (2026-11-10)."""
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "STATUS_PROBE_TIMEOUT_S", 0.5)
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        with pytest.raises(SystemExit) as exc:
            _run_status(["status", "--port", str(silent.getsockname()[1])])
    assert exc.value.code == 1
    assert "no server reachable" in capsys.readouterr().err


def test_owner_login_item_status_reads_the_users_launchagents(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # HOME → a throwaway tree, so the verb inspects an empty LaunchAgents dir (nothing
    # installed) and never touches the real user's login items. `status` is read-only.
    monkeypatch.setenv("HOME", str(tmp_path))
    _run_owner_login_item(["owner-login-item", "status"])
    out = capsys.readouterr().out
    assert out.startswith("a2kay: login item dev.a2kay.menubar:")
    assert "installed=False" in out  # no plist under the throwaway HOME


def test_owner_login_item_install_passes_the_inbox_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from a2kay.owner import login_item as li  # noqa: PLC0415

    seen: dict[str, object] = {}

    def fake_install(**kwargs: object) -> Path:
        seen.update(kwargs)
        return tmp_path / "x.plist"

    monkeypatch.setattr(li, "install", fake_install)  # the real one would load a launchd job
    _run_owner_login_item(["owner-login-item", "install", "--vault", str(tmp_path / "v"), "--inbox", str(tmp_path / "in")])
    assert seen["inbox_dir"] == tmp_path / "in"


def test_owner_update_runs_the_update_of_this_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[Path, str, int, float]] = []

    def fake_update(checkout: Path, machine: update.Machine, *, instance: str, port: int, wait: float) -> None:
        seen.append((checkout, instance, port, wait))

    monkeypatch.setattr(update, "update", fake_update)  # the real one would pull, install and restart

    run_owner_update(["owner-update", "--port", "7900", "--wait", "5"])

    assert seen == [(Path(__file__).resolve().parents[3], "default", 7900, 5.0)]


def test_owner_update_says_why_it_stopped(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(checkout: Path, machine: update.Machine, *, instance: str, port: int, wait: float) -> None:
        msg = "on branch 'topic', not main"
        raise update.UpdateError(msg)

    monkeypatch.setattr(update, "update", refuse)

    with pytest.raises(SystemExit) as stopped:
        run_owner_update(["owner-update"])

    assert stopped.value.code == 1
    assert "a2kay: update stopped: on branch 'topic', not main" in capsys.readouterr().err
