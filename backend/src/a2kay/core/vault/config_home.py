from __future__ import annotations

import os
from pathlib import Path


def default_config_root() -> Path:
    env = os.environ.get("A2KAY_CONFIG_HOME")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    return Path.home() / ".config"


VAULT_ENV = "A2KAY_VAULT"


def default_vault_root() -> Path:
    env = os.environ.get(VAULT_ENV)
    if env:
        return Path(env)
    return Path.cwd()


__all__ = ["VAULT_ENV", "default_config_root", "default_vault_root"]
