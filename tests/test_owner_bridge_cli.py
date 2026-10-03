"""The owner-bridge CLI helpers: ``a2kay token`` and ``a2kay status``.

``token`` prints a stable per-instance secret for the ``.mcp.json`` recipe; ``status``
is the human-facing diagnostic that turns a down server (which Claude Code shows as an
opaque ``-32000``) into a legible "start a2kay first" with the exact command.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.__main__ import _run_owner_login_item, _run_status, _run_token

if TYPE_CHECKING:
    from pathlib import Path


def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Point config-home + cwd at a throwaway tree so no real state is touched."""
    monkeypatch.setenv("A2KAY_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)


def test_token_prints_a_stable_secret(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _isolate(monkeypatch, tmp_path)
    _run_token(["token"])
    first = capsys.readouterr().out.strip()
    assert first  # a non-empty token
    _run_token(["token"])
    assert capsys.readouterr().out.strip() == first  # stable across invocations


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
