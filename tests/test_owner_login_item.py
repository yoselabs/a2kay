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

from a2kay import owner_login_item as li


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
        program_args=["/abs/uv", "run", "--project", "/checkout", "--extra", "desktop", "python", "-m", "a2kay.menubar.app"],
        working_dir=Path("/checkout"),
        environment={"A2KAY_VAULT": "/vault"},
        log_path=tmp_path / "login-item.log",
    )
    parsed = plistlib.loads(doc.encode())
    assert parsed["Label"] == "dev.a2kay.menubar"
    assert parsed["RunAtLoad"] is True
    assert parsed["KeepAlive"] is True  # launchd keeps the SUPERVISOR alive; it keeps the serve child alive
    assert parsed["ProgramArguments"][0] == "/abs/uv"  # absolute — launchd has a minimal PATH
    assert parsed["ProgramArguments"][-3:] == ["python", "-m", "a2kay.menubar.app"]
    assert parsed["EnvironmentVariables"]["A2KAY_VAULT"] == "/vault"
    assert parsed["WorkingDirectory"] == "/checkout"
    assert parsed["StandardOutPath"].endswith("login-item.log")


def test_program_arguments_match_the_app_launcher() -> None:
    args = li.program_arguments(Path("/checkout"), uv="/abs/uv")
    assert args == ["/abs/uv", "run", "--project", "/checkout", "--extra", "desktop", "python", "-m", "a2kay.menubar.app"]


def test_install_status_uninstall_round_trip(tmp_path: Path) -> None:
    agents = tmp_path / "LaunchAgents"
    ctl = FakeLaunchctl()
    plist = li.install(
        instance="default",
        vault_root=tmp_path / "vault",
        project=tmp_path / "checkout",
        agents_dir=agents,
        run_launchctl=ctl,
        uv="/abs/uv",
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


def test_uninstall_absent_is_a_clean_noop(tmp_path: Path) -> None:
    ctl = FakeLaunchctl()
    assert li.uninstall(instance="default", agents_dir=tmp_path / "LaunchAgents", run_launchctl=ctl) is False


def test_module_imports_without_the_desktop_extra() -> None:
    # No rumps/PyObjC pulled in, and the menubar app module is not imported as a side
    # effect (it is only ever a subprocess command string).
    code = (
        "import sys\n"
        "import a2kay.owner_login_item\n"
        "assert 'rumps' not in sys.modules, sorted(m for m in sys.modules if 'rumps' in m)\n"
        "assert 'a2kay.menubar.app' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
