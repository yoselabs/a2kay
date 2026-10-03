"""macOS LaunchAgent login item — Layer 2 of the self-healing owner (serve-owner-conflict-error).

Layer 1 (`owner_daemon.supervise()`) keeps the **serve child** alive inside a running
supervisor; this keeps the **supervisor itself** alive across login and reboot. A
per-user ``~/Library/LaunchAgents/<label>.plist`` with ``RunAtLoad`` + ``KeepAlive``
starts the menu-bar app at login and lets launchd relaunch it if it dies. The two
layers compose: launchd → supervisor → serve child.

This module is **core**, not desktop: it manages the menu-bar app only as a subprocess
command string (never an import of :mod:`a2kay.menubar`), so it stays importable with
no ``rumps``/PyObjC present and the "desktop shell stays optional" boundary holds. All
launchd effects go through an injected ``run_launchctl`` runner so the logic is
unit-tested against a temp LaunchAgents dir without touching the real user launchd.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

# The LaunchAgent label for the default instance matches the .app bundle id in
# packaging/macos/build_app.sh; other instances get a unique suffix so several can
# each own a login item.
_BUNDLE_LABEL = "dev.a2kay.menubar"


class LoginItemError(RuntimeError):
    """launchd refused an operation the login item depends on."""


class _LaunchctlResult(Protocol):
    returncode: int


class _Launchctl(Protocol):
    def __call__(self, cmd: list[str]) -> _LaunchctlResult: ...


@dataclass(frozen=True)
class LoginItemStatus:
    """Whether the login item's plist is on disk and whether launchd has it loaded."""

    label: str
    plist_path: Path
    installed: bool  # the plist file exists
    loaded: bool  # launchd knows the label (RunAtLoad will fire it at login)


def plist_label(instance: str = "default") -> str:
    """The launchd label for an instance — unique per instance so several can coexist."""
    return _BUNDLE_LABEL if instance == "default" else f"{_BUNDLE_LABEL}.{instance}"


# launchd starts agents with this PATH and nothing else.
_LAUNCHD_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
# What the server shells out to by name: history commits with git, attachments go through
# git-lfs, the LLM jobs run claude.
_TOOLS = ("git", "git-lfs", "claude")


def program_arguments(python: str) -> list[str]:
    """The menu-bar app under the interpreter a2kay is installed in — a ``uv tool``
    environment or a checkout's venv alike, with nothing needed on PATH to start it."""
    return [python, "-m", "a2kay.menubar.app"]


def launch_path(which: Callable[[str], str | None] = shutil.which) -> str:
    """launchd's PATH with the folders holding git, git-lfs and claude in front.

    launchd hides Homebrew's ``/opt/homebrew/bin`` and ``~/.local/bin``, so a server started
    at login found no git-lfs and refused binary attachments (``lfs_missing``), and its LLM
    jobs found no claude (``NoProviderError``), on a Mac that had both.
    """
    folders: list[str] = []
    for tool in _TOOLS:
        found = which(tool)
        if found is None:
            continue
        folder = str(Path(found).parent)
        if folder not in folders and folder not in _LAUNCHD_PATH:
            folders.append(folder)
    return ":".join([*folders, *_LAUNCHD_PATH])


def render_plist(
    *,
    label: str,
    program_args: Sequence[str],
    working_dir: Path,
    environment: dict[str, str],
    log_path: Path,
    run_at_load: bool = True,
    keep_alive: bool = True,
) -> str:
    """Render the LaunchAgent plist (a pure string — no filesystem or launchd effects)."""
    doc = {
        "Label": label,
        "ProgramArguments": list(program_args),
        "WorkingDirectory": str(working_dir),
        "EnvironmentVariables": dict(environment),
        "RunAtLoad": run_at_load,
        "KeepAlive": keep_alive,
        "StandardOutPath": str(log_path),
        "StandardErrorPath": str(log_path),
        "ProcessType": "Interactive",  # a GUI menu-bar agent, not a batch job
    }
    return plistlib.dumps(doc).decode()


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _default_runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def install(
    *,
    instance: str = "default",
    vault_root: Path,
    agents_dir: Path,
    run_launchctl: _Launchctl,
    config_home: Path | None = None,
    python: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    inbox_dir: Path | None = None,
) -> Path:
    """Write the login-item plist and load it into launchd; return the plist path.

    The plist runs the menu bar under ``python`` (default: the interpreter running this
    install, which is the one a2kay is installed in), pinned to ``vault_root`` via
    ``A2KAY_VAULT`` so cwd never decides the vault. ``inbox_dir`` becomes
    ``A2KAY_INBOX_DIR``, the folder the adopt-inbox sweep copies into the vault; without
    it the inbox stays off. ``config_home`` (when given) is both
    propagated to the child and used to place the child's log under the instance's
    derived root — and keeps tests off the real config home.
    """
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415 — core, but lazy to keep import cost off callers

    label = plist_label(instance)
    layout = VaultLayout.resolve(instance, vault_root, config_home)
    log_path = layout.derived_root / "login-item.log"
    environment = {"A2KAY_VAULT": str(vault_root), "PATH": launch_path(which)}
    if inbox_dir is not None:
        environment["A2KAY_INBOX_DIR"] = str(inbox_dir.absolute())
    if config_home is not None:
        environment["A2KAY_CONFIG_HOME"] = str(config_home)

    doc = render_plist(
        label=label,
        program_args=program_arguments(python or sys.executable),
        working_dir=vault_root,
        environment=environment,
        log_path=log_path,
    )
    agents_dir.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    plist_path = agents_dir / f"{label}.plist"
    plist_path.write_text(doc, encoding="utf-8")
    result = run_launchctl(["launchctl", "bootstrap", _domain(), str(plist_path)])
    if result.returncode != 0:
        # launchd refused — the label is already loaded, or the domain rejects it.
        # Leaving the plist behind would make `status` report installed-but-not-loaded
        # forever, so the failed install undoes its own write.
        plist_path.unlink(missing_ok=True)
        msg = f"launchctl bootstrap refused {label} (exit {result.returncode})"
        raise LoginItemError(msg)
    return plist_path


def uninstall(*, instance: str = "default", agents_dir: Path, run_launchctl: _Launchctl) -> bool:
    """Unload the login item and remove its plist; return whether anything was removed."""
    label = plist_label(instance)
    plist_path = agents_dir / f"{label}.plist"
    if not plist_path.exists():
        return False
    run_launchctl(["launchctl", "bootout", f"{_domain()}/{label}"])
    plist_path.unlink(missing_ok=True)
    return True


def status(*, instance: str = "default", agents_dir: Path, run_launchctl: _Launchctl) -> LoginItemStatus:
    """Report whether the plist is on disk and whether launchd currently has it loaded."""
    label = plist_label(instance)
    plist_path = agents_dir / f"{label}.plist"
    loaded = run_launchctl(["launchctl", "print", f"{_domain()}/{label}"]).returncode == 0
    return LoginItemStatus(label=label, plist_path=plist_path, installed=plist_path.exists(), loaded=loaded)


__all__ = [
    "LoginItemError",
    "LoginItemStatus",
    "install",
    "launch_path",
    "plist_label",
    "program_arguments",
    "render_plist",
    "status",
    "uninstall",
]
