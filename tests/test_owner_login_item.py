"""The LaunchAgent login item — Layer 2 of the self-healing owner (GUI-free core).

These tests render the plist and round-trip install→status→uninstall against an
**injected** LaunchAgents directory and a **fake** ``launchctl`` runner, so the real
``~/Library/LaunchAgents`` and the user's launchd are never touched. The module is
core: it manages the menu-bar app only as a subprocess command string, so it imports
with no ``rumps``/PyObjC present.
"""

from __future__ import annotations

import plistlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from a2kay.owner import login_item as li

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass
class _Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class FakeLaunchctl:
    """Records launchctl invocations and tracks which labels are 'loaded'."""

    def __init__(self) -> None:
        self.loaded: set[str] = set()
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> _Result:
        self.calls.append(cmd)
        sub = cmd[1]
        if sub == "bootstrap":  # launchctl bootstrap gui/<uid> <plist>
            self.loaded.add(Path(cmd[3]).stem)
            return _Result(0)
        if sub == "bootout":  # launchctl bootout gui/<uid>/<label>
            self.loaded.discard(cmd[2].rsplit("/", 1)[-1])
            return _Result(0)
        if sub == "print":  # launchctl print gui/<uid>/<label>
            return _Result(0 if cmd[2].rsplit("/", 1)[-1] in self.loaded else 1)
        return _Result(0)


def test_label_is_instance_unique() -> None:
    assert li.plist_label("default") == "dev.a2kay.menubar"  # matches the bundle id
    assert li.plist_label("work") == "dev.a2kay.menubar.work"


def test_render_plist_declares_run_at_load_keepalive_and_the_vault_env(tmp_path: Path) -> None:
    doc = li.render_plist(
        label="dev.a2kay.menubar",
        program_args=li.program_arguments("/tools/a2kay/bin/python"),
        working_dir=Path("/vault"),
        environment={"A2KAY_VAULT": "/vault"},
        log_path=tmp_path / "login-item.log",
    )
    parsed = plistlib.loads(doc.encode())
    assert parsed["Label"] == "dev.a2kay.menubar"
    assert parsed["RunAtLoad"] is True
    assert parsed["KeepAlive"] is True  # launchd keeps the SUPERVISOR alive; it keeps the serve child alive
    assert parsed["ProgramArguments"] == ["/tools/a2kay/bin/python", "-m", "a2kay.menubar.app"]
    assert parsed["EnvironmentVariables"]["A2KAY_VAULT"] == "/vault"
    assert parsed["WorkingDirectory"] == "/vault"
    assert parsed["StandardOutPath"].endswith("login-item.log")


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


def _which(found: dict[str, str]) -> Callable[[str], str | None]:
    return found.get


def test_path_puts_the_git_lfs_folder_before_launchds_default() -> None:
    which = _which({"git": "/usr/bin/git", "git-lfs": "/opt/homebrew/bin/git-lfs"})
    assert li.launch_path(which) == "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def test_path_is_launchds_default_when_nothing_is_found_elsewhere() -> None:
    assert li.launch_path(_which({})) == "/usr/bin:/bin:/usr/sbin:/sbin"
    assert li.launch_path(_which({"git": "/usr/bin/git"})) == "/usr/bin:/bin:/usr/sbin:/sbin"


def test_path_names_each_folder_once() -> None:
    which = _which({"git": "/opt/homebrew/bin/git", "git-lfs": "/opt/homebrew/bin/git-lfs"})
    assert li.launch_path(which) == "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def test_install_writes_the_path(tmp_path: Path) -> None:
    plist = li.install(
        vault_root=tmp_path / "vault",
        agents_dir=tmp_path / "LaunchAgents",
        run_launchctl=FakeLaunchctl(),
        config_home=tmp_path / "config",
        which=_which({"git-lfs": "/opt/homebrew/bin/git-lfs"}),
    )
    env = plistlib.loads(plist.read_bytes())["EnvironmentVariables"]
    assert env["PATH"] == "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def test_install_status_uninstall_round_trip(tmp_path: Path) -> None:
    agents = tmp_path / "LaunchAgents"
    ctl = FakeLaunchctl()
    plist = li.install(
        instance="default",
        vault_root=tmp_path / "vault",
        agents_dir=agents,
        run_launchctl=ctl,
        config_home=tmp_path / "config",
    )
    assert plist.exists() and plist == agents / "dev.a2kay.menubar.plist"
    assert any(c[1] == "bootstrap" for c in ctl.calls)  # it was loaded, not just written

    st = li.status(instance="default", agents_dir=agents, run_launchctl=ctl)
    assert st.installed is True and st.loaded is True

    removed = li.uninstall(instance="default", agents_dir=agents, run_launchctl=ctl)
    assert removed is True
    assert not plist.exists()
    st2 = li.status(instance="default", agents_dir=agents, run_launchctl=ctl)
    assert st2.installed is False and st2.loaded is False


class RefusingLaunchctl(FakeLaunchctl):
    """`launchctl bootstrap` refuses — the label is already loaded, or the domain rejects it."""

    def __call__(self, cmd: list[str]) -> _Result:
        if cmd[1] == "bootstrap":
            self.calls.append(cmd)
            return _Result(5, stderr="Bootstrap failed: 5: Input/output error")
        return super().__call__(cmd)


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


def test_uninstall_absent_is_a_clean_noop(tmp_path: Path) -> None:
    ctl = FakeLaunchctl()
    assert li.uninstall(instance="default", agents_dir=tmp_path / "LaunchAgents", run_launchctl=ctl) is False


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


def test_path_includes_the_folder_holding_claude() -> None:
    """The LLM jobs shell out to `claude`; launchd's PATH hid ~/.local/bin (NoProviderError)."""
    which = _which({"git": "/usr/bin/git", "claude": "/Users/u/.local/bin/claude"})
    assert li.launch_path(which) == "/Users/u/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
