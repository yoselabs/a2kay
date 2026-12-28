"""Where a2kay's machine-local config tree lives, and which vault a command means by default.

Substrate, not a service: it reads environment variables. It sat in
``services/ontology_store`` because the ontology was the first thing to need a config root, which meant
``core.vault.layout`` — the module every path resolves through — imported a service to find out where ``~/.config`` is.

Per ADR 0011 the per-instance tree is ``<config root>/a2kay/<instance>/``; the root
itself is the bare config home, with no app suffix.
"""

from __future__ import annotations

import os
from pathlib import Path


def default_config_root() -> Path:
    """Resolve a2kay's config base: `$A2KAY_CONFIG_HOME`, else the XDG config dir.

    The a2kay-specific `a2kay/<instance>/` derived tree hangs off this base (see
    :class:`~a2kay.core.vault.layout.VaultLayout`), so the base itself is the bare config
    home — no app suffix.
    """
    env = os.environ.get("A2KAY_CONFIG_HOME")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    return Path.home() / ".config"


#: The vault a command means when it names none: the menu bar's launcher, a login item and a
#: container set it, so the working directory never decides the vault (ADR 0066).
VAULT_ENV = "A2KAY_VAULT"


def default_vault_root() -> Path:
    """The vault a command serves or reaches when given none: `$A2KAY_VAULT`, else the current folder.

    ``docker exec a2kay a2kay sync`` runs in the container's working directory, not the vault;
    the variable makes it find the vault (and through it the running server) with no flag.
    """
    env = os.environ.get(VAULT_ENV)
    if env:
        return Path(env)
    return Path.cwd()


__all__ = ["VAULT_ENV", "default_config_root", "default_vault_root"]
