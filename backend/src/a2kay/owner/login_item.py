"""macOS LaunchAgent login item — Layer 2 of the self-healing owner (serve-owner-conflict-error).

Layer 1 (`owner_daemon.supervise()`) keeps the **serve child** alive inside a running
supervisor; this keeps the **supervisor itself** alive across login and reboot. A
per-user ``~/Library/LaunchAgents/<label>.plist`` with ``RunAtLoad`` + ``KeepAlive``
starts the menu-bar app at login and lets launchd relaunch it if it dies. The two
layers compose: launchd → supervisor → serve child.

This module is **core**, not desktop: it manages the menu-bar app only as a subprocess
command string (never an import of :mod:`a2kay.menubar`), so it stays importable with
no ``rumps``/PyObjC present and the "desktop shell stays optional" boundary holds. The
plist, launchctl and the PATH launchd starts with belong to the shelf's ``launchd-agent``;
this module holds a2kay's policy over it: the label per instance, the program, the tools
it shells out to, and the ``A2KAY_*`` environment.
"""

from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import launchd_agent
from launchd_agent import Launchctl, LoginItemStatus
from pydantic import BaseModel

if TYPE_CHECKING:
    from collections.abc import Mapping

# The LaunchAgent label of the default instance; other instances get a suffix so several can
# each own a login item.
_BUNDLE_LABEL = "dev.a2kay.menubar"

# What the server shells out to by name: history commits with git, attachments go through
# git-lfs, the LLM jobs run claude.
_TOOLS = ("git", "git-lfs", "claude")


class LoginItemError(RuntimeError):
    """launchd refused an operation the login item depends on."""


class _Plist(BaseModel):
    """The part of the login item's plist a2kay reads back."""

    EnvironmentVariables: dict[str, str] = {}


def plist_label(instance: str = "default") -> str:
    """The launchd label for an instance — unique per instance so several can coexist."""
    return _BUNDLE_LABEL if instance == "default" else f"{_BUNDLE_LABEL}.{instance}"


def program_arguments(python: str) -> list[str]:
    """The menu-bar app under the interpreter a2kay is installed in — the ``uv tool``
    environment ``just install-owner`` builds from uv.lock, or a checkout's venv alike, with nothing needed on PATH to start it."""
    return [python, "-m", "a2kay.menubar.app"]


def launch_path(env: Mapping[str, str] = os.environ) -> str:
    """launchd's PATH with the folders holding git, git-lfs and claude in front.

    launchd hides Homebrew's ``/opt/homebrew/bin`` and ``~/.local/bin``, so a server started
    at login found no git-lfs and refused binary attachments (``lfs_missing``), and its LLM
    jobs found no claude (``NoProviderError``), on a Mac that had both.
    """
    return launchd_agent.launch_path(_TOOLS, env)


def install(
    *,
    instance: str = "default",
    vault_root: Path,
    agents_dir: Path,
    run_launchctl: Launchctl,
    config_home: Path | None = None,
    python: str | None = None,
    env: Mapping[str, str] = os.environ,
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

    Raises :class:`LoginItemError` when launchd refuses; no plist is left behind.
    """
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415 — core, but lazy to keep import cost off callers

    layout = VaultLayout.resolve(instance, vault_root, config_home)
    environment = {"A2KAY_VAULT": str(vault_root), "PATH": launch_path(env)}
    if inbox_dir is not None:
        environment["A2KAY_INBOX_DIR"] = str(inbox_dir.absolute())
    if config_home is not None:
        environment["A2KAY_CONFIG_HOME"] = str(config_home)
    try:
        return launchd_agent.install(
            label=plist_label(instance),
            argv=program_arguments(python or sys.executable),
            env=environment,
            log_path=layout.derived_root / "login-item.log",
            agents_dir=agents_dir,
            working_dir=vault_root,
            run_launchctl=run_launchctl,
        )
    except launchd_agent.LaunchdError as exc:
        raise LoginItemError(str(exc)) from exc


def uninstall(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> bool:
    """Unload the login item and remove its plist; return whether anything was removed."""
    return launchd_agent.uninstall(plist_label(instance), agents_dir=agents_dir, run_launchctl=run_launchctl)


def stop(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> None:
    """Unload the login item and keep its plist: launchd relaunches a killed process, so
    this is the only way to pause the supervised server for an offline task.

    Raises :class:`LoginItemError` when nothing is installed or launchd refuses.
    """
    label = plist_label(instance)
    _require_plist(label, agents_dir)
    result = run_launchctl(["launchctl", "bootout", f"{launchd_agent.domain()}/{label}"])
    if result.returncode != 0:
        msg = f"launchctl bootout refused {label} (exit {result.returncode}); is it already stopped?"
        raise LoginItemError(msg)


def start(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> None:
    """Load an installed, stopped login item back into launchd; it starts the server again.

    Raises :class:`LoginItemError` when nothing is installed or launchd refuses.
    """
    label = plist_label(instance)
    path = _require_plist(label, agents_dir)
    result = run_launchctl(["launchctl", "bootstrap", launchd_agent.domain(), str(path)])
    if result.returncode != 0:
        msg = f"launchctl bootstrap refused {label} (exit {result.returncode}); is it already running?"
        raise LoginItemError(msg)


def restart(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> None:
    """Kill the loaded login item's program and start it again, so it runs the code now installed.

    Raises :class:`LoginItemError` when nothing is installed or launchd refuses.
    """
    label = plist_label(instance)
    _require_plist(label, agents_dir)
    result = run_launchctl(["launchctl", "kickstart", "-k", f"{launchd_agent.domain()}/{label}"])
    if result.returncode != 0:
        msg = f"launchctl kickstart refused {label} (exit {result.returncode}); is it loaded?"
        raise LoginItemError(msg)


def owner_vault(*, instance: str = "default", agents_dir: Path, env: Mapping[str, str] = os.environ) -> Path:
    """``$A2KAY_VAULT``, else the login item's own ``A2KAY_VAULT`` from its plist; never a guessed folder."""
    if named := env.get("A2KAY_VAULT"):
        return Path(named)
    path = launchd_agent.plist_path(plist_label(instance), agents_dir)
    if not path.is_file():
        msg = f"no owner vault: $A2KAY_VAULT is unset and {path} does not exist"
        raise LoginItemError(msg)
    try:
        found = _Plist.model_validate(plistlib.loads(path.read_bytes())).EnvironmentVariables.get("A2KAY_VAULT")
    except (plistlib.InvalidFileException, ValueError, OSError) as exc:
        msg = f"no owner vault: $A2KAY_VAULT is unset and {path} is unreadable: {exc}"
        raise LoginItemError(msg) from exc
    if not found:
        msg = f"no owner vault: $A2KAY_VAULT is unset and {path} sets no A2KAY_VAULT"
        raise LoginItemError(msg)
    return Path(found)


def _require_plist(label: str, agents_dir: Path) -> Path:
    path = launchd_agent.plist_path(label, agents_dir)
    if not path.exists():
        msg = f"no login item {label} installed; run `a2kay owner-login-item install` first"
        raise LoginItemError(msg)
    return path


def status(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> LoginItemStatus:
    """Report whether the plist is on disk and whether launchd currently has it loaded."""
    return launchd_agent.status(plist_label(instance), agents_dir=agents_dir, run_launchctl=run_launchctl)


__all__ = [
    "LoginItemError",
    "LoginItemStatus",
    "install",
    "launch_path",
    "owner_vault",
    "plist_label",
    "program_arguments",
    "restart",
    "start",
    "status",
    "stop",
    "uninstall",
]
