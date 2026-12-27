"""The LaunchAgent login item — Layer 2 of the self-healing owner (GUI-free core).

a2kay's policy over the shelf's ``launchd-agent`` (whose own tests cover the plist, the
round trip and a refused bootstrap): the label per instance, the interpreter, the tools on
PATH, the ``A2KAY_*`` environment, and a refused bootstrap reaching the menu bar as
``LoginItemError``. Installs run against an **injected** LaunchAgents directory and a
**fake** ``launchctl``, so the real ``~/Library/LaunchAgents`` is never touched.
"""

from __future__ import annotations

import plistlib
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from launchd_agent.testing import FakeLaunchctl, RefusingLaunchctl

from a2kay.owner import login_item as li

if TYPE_CHECKING:
    from collections.abc import Callable


def test_label_is_instance_unique() -> None:
    assert li.plist_label("default") == "dev.a2kay.menubar"
    assert li.plist_label("work") == "dev.a2kay.menubar.work"


def test_the_login_item_runs_the_interpreter_a2kay_is_installed_in(tmp_path: Path) -> None:
    """No checkout and no uv at login: a `uv tool install` has neither."""
    plist = li.install(
        vault_root=tmp_path / "vault",
        agents_dir=tmp_path / "LaunchAgents",
        run_launchctl=FakeLaunchctl(),
        config_home=tmp_path / "config",
    )
    parsed = plistlib.loads(plist.read_bytes())
    assert parsed["ProgramArguments"] == [sys.executable, "-m", "a2kay.menubar.app"]
    assert Path(parsed["ProgramArguments"][0]).is_absolute()
    assert parsed["WorkingDirectory"] == str(tmp_path / "vault")


def _tool_dir(folder: Path, *tools: str) -> Path:
    """A folder holding executable stand-ins for ``tools``: the PATH the launch path is built from."""
    folder.mkdir(parents=True, exist_ok=True)
    for tool in tools:
        (folder / tool).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / tool).chmod(0o755)
    return folder


def test_install_writes_the_path(tmp_path: Path) -> None:
    plist = li.install(
        vault_root=tmp_path / "vault",
        agents_dir=tmp_path / "LaunchAgents",
        run_launchctl=FakeLaunchctl(),
        config_home=tmp_path / "config",
        env={"PATH": str(_tool_dir(tmp_path / "homebrew", "git-lfs"))},
    )
    env = plistlib.loads(plist.read_bytes())["EnvironmentVariables"]
    assert env["PATH"] == f"{tmp_path / 'homebrew'}:/usr/bin:/bin:/usr/sbin:/sbin"


def test_install_reports_a_refused_bootstrap(tmp_path: Path) -> None:
    """A non-zero `launchctl bootstrap` is a failed install, not a successful one.

    `_LaunchctlResult` exists to carry `returncode` and `status` already checks it;
    `install` discarded it, so the menu bar told the user the login item was set up
    when launchd had refused it and nothing would start at boot.
    """
    agents = tmp_path / "LaunchAgents"
    ctl = RefusingLaunchctl()
    with pytest.raises(li.LoginItemError) as excinfo:
        li.install(
            instance="default",
            vault_root=tmp_path / "vault",
            agents_dir=agents,
            run_launchctl=ctl,
            config_home=tmp_path / "config",
        )
    assert "5" in str(excinfo.value)
    # The plist is cleaned up: a file on disk with nothing loaded reads as installed.
    assert not (agents / "dev.a2kay.menubar.plist").exists()


def test_module_imports_without_the_desktop_extra() -> None:
    # No rumps/PyObjC pulled in, and the menubar app module is not imported as a side
    # effect (it is only ever a subprocess command string).
    code = (
        "import sys\n"
        "import a2kay.owner.login_item\n"
        "assert 'rumps' not in sys.modules, sorted(m for m in sys.modules if 'rumps' in m)\n"
        "assert 'a2kay.menubar.app' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_install_with_an_inbox_folder_carries_it(tmp_path: Path) -> None:
    plist = li.install(
        vault_root=tmp_path / "vault",
        agents_dir=tmp_path / "LaunchAgents",
        run_launchctl=FakeLaunchctl(),
        config_home=tmp_path / "config",
        inbox_dir=tmp_path / "Drop" / "Inbox",
    )
    env = plistlib.loads(plist.read_bytes())["EnvironmentVariables"]
    assert env["A2KAY_INBOX_DIR"] == str((tmp_path / "Drop" / "Inbox").absolute())


def test_install_without_an_inbox_folder_carries_none(tmp_path: Path) -> None:
    plist = li.install(
        vault_root=tmp_path / "vault",
        agents_dir=tmp_path / "LaunchAgents",
        run_launchctl=FakeLaunchctl(),
        config_home=tmp_path / "config",
    )
    assert "A2KAY_INBOX_DIR" not in plistlib.loads(plist.read_bytes())["EnvironmentVariables"]


def test_path_includes_the_folder_holding_claude(tmp_path: Path) -> None:
    """The LLM jobs shell out to `claude`; launchd's PATH hid ~/.local/bin (NoProviderError)."""
    local = _tool_dir(tmp_path / "local", "claude")
    assert li.launch_path({"PATH": str(local)}) == f"{local}:/usr/bin:/bin:/usr/sbin:/sbin"


@pytest.mark.parametrize("action", [li.stop, li.start])
def test_stop_and_start_report_a_launchctl_refusal(tmp_path: Path, action: Callable[..., None]) -> None:
    """The return code is part of the contract: a refused bootout/bootstrap is an error, not a quiet success."""
    agents = tmp_path / "LaunchAgents"
    li.install(vault_root=tmp_path / "vault", agents_dir=agents, run_launchctl=FakeLaunchctl(), config_home=tmp_path / "config")
    with pytest.raises(li.LoginItemError, match=r"refused dev\.a2kay\.menubar"):
        action(agents_dir=agents, run_launchctl=lambda _cmd: subprocess.CompletedProcess(_cmd, 5))


def _installed(tmp_path: Path, vault: str | None) -> Path:
    """A LaunchAgents folder holding the plist as ``install`` writes it, with or without a vault."""
    agents = tmp_path / "LaunchAgents"
    agents.mkdir()
    environment = {"PATH": "/usr/bin"} | ({"A2KAY_VAULT": vault} if vault is not None else {})
    _ = (agents / "dev.a2kay.menubar.plist").write_bytes(plistlib.dumps({"EnvironmentVariables": environment}))
    return agents


def test_the_owner_vault_is_the_environments_when_set(tmp_path: Path) -> None:
    agents = _installed(tmp_path, "/from/plist")
    assert li.owner_vault(agents_dir=agents, env={"A2KAY_VAULT": "/from/env"}) == Path("/from/env")


def test_the_owner_vault_is_the_login_items_own_when_the_environment_names_none(tmp_path: Path) -> None:
    agents = _installed(tmp_path, "/from/plist")
    assert li.owner_vault(agents_dir=agents, env={}) == Path("/from/plist")


@pytest.mark.parametrize("vault", [None, ""])
def test_a_login_item_without_a_vault_is_named(tmp_path: Path, vault: str | None) -> None:
    with pytest.raises(li.LoginItemError, match="sets no A2KAY_VAULT"):
        _ = li.owner_vault(agents_dir=_installed(tmp_path, vault), env={})


def test_no_environment_and_no_login_item_is_named(tmp_path: Path) -> None:
    with pytest.raises(li.LoginItemError, match=r"dev\.a2kay\.menubar\.plist does not exist"):
        _ = li.owner_vault(agents_dir=tmp_path, env={})


def test_an_unreadable_plist_is_named(tmp_path: Path) -> None:
    _ = (tmp_path / "dev.a2kay.menubar.plist").write_bytes(b"not a plist")
    with pytest.raises(li.LoginItemError, match="unreadable"):
        _ = li.owner_vault(agents_dir=tmp_path, env={})


def test_restart_kills_and_starts_the_loaded_item(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def launchctl(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    li.restart(agents_dir=_installed(tmp_path, "/v"), run_launchctl=launchctl)

    assert calls[-1][:3] == ["launchctl", "kickstart", "-k"]
    assert calls[-1][3].endswith("/dev.a2kay.menubar")


def test_restart_that_launchd_refuses_is_reported(tmp_path: Path) -> None:
    with pytest.raises(li.LoginItemError, match="kickstart refused"):
        li.restart(agents_dir=_installed(tmp_path, "/v"), run_launchctl=lambda cmd: subprocess.CompletedProcess(cmd, 3, "", ""))
