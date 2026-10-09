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
