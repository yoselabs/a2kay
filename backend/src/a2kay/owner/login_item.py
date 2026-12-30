from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import launchd_agent
from launchd_agent import Launchctl, LoginItemStatus
from pydantic import BaseModel

from a2kay.core.vault.layout import VaultLayout

if TYPE_CHECKING:
    from collections.abc import Mapping

_BUNDLE_LABEL = "dev.a2kay.menubar"

_TOOLS = ("git", "git-lfs", "claude")


class LoginItemError(RuntimeError):
    pass


class _Plist(BaseModel):
    EnvironmentVariables: dict[str, str] = {}


def plist_label(instance: str = "default") -> str:
    return _BUNDLE_LABEL if instance == "default" else f"{_BUNDLE_LABEL}.{instance}"


def program_arguments(python: str) -> list[str]:
    return [python, "-m", "a2kay.menubar.app"]


def launch_path(env: Mapping[str, str] = os.environ) -> str:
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
    layout = VaultLayout.resolve(instance, vault_root, config_home)
    environment = {"A2KAY_VAULT": str(vault_root), "PATH": launch_path(env)}
    path = launchd_agent.plist_path(plist_label(instance), agents_dir)
    kept = _Plist.model_validate(plistlib.loads(path.read_bytes())).EnvironmentVariables if path.is_file() else {}
    if "A2KAY_SYNC_MERGE" in env or "A2KAY_SYNC_MERGE" in kept:
        environment["A2KAY_SYNC_MERGE"] = env.get("A2KAY_SYNC_MERGE", kept.get("A2KAY_SYNC_MERGE", ""))
    if inbox_dir is not None:
        environment["A2KAY_INBOX_DIR"] = str(inbox_dir.absolute())
    if config_home is not None:
        environment["A2KAY_CONFIG_HOME"] = str(config_home)
    try:
        _ = launchd_agent.uninstall(plist_label(instance), agents_dir=agents_dir, run_launchctl=run_launchctl)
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
    return launchd_agent.uninstall(plist_label(instance), agents_dir=agents_dir, run_launchctl=run_launchctl)


def stop(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> None:
    label = plist_label(instance)
    _require_plist(label, agents_dir)
    result = run_launchctl(["launchctl", "bootout", f"{launchd_agent.domain()}/{label}"])
    if result.returncode != 0:
        msg = f"launchctl bootout refused {label} (exit {result.returncode}); is it already stopped?"
        raise LoginItemError(msg)


def start(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> None:
    label = plist_label(instance)
    path = _require_plist(label, agents_dir)
    result = run_launchctl(["launchctl", "bootstrap", launchd_agent.domain(), str(path)])
    if result.returncode != 0:
        msg = f"launchctl bootstrap refused {label} (exit {result.returncode}); is it already running?"
        raise LoginItemError(msg)


def restart(*, instance: str = "default", agents_dir: Path, run_launchctl: Launchctl) -> None:
    label = plist_label(instance)
    _require_plist(label, agents_dir)
    result = run_launchctl(["launchctl", "kickstart", "-k", f"{launchd_agent.domain()}/{label}"])
    if result.returncode != 0:
        msg = f"launchctl kickstart refused {label} (exit {result.returncode}); is it loaded?"
        raise LoginItemError(msg)


def owner_vault(*, instance: str = "default", agents_dir: Path, env: Mapping[str, str] = os.environ) -> Path:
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
