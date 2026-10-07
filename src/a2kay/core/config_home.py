"""Where a2kay's machine-local config tree lives.

Substrate, not a service: it reads two environment variables. It sat in
``services/ontology_store`` because the ontology was the first thing to need a config root, which meant ``core.layout`` — the module every
path resolves through — imported a service to find out where ``~/.config`` is.

Per ADR 0011 the per-instance tree is ``<config root>/a2kay/<instance>/``; the root
itself is the bare config home, with no app suffix.
"""

from __future__ import annotations

import os
from pathlib import Path


def default_config_root() -> Path:
    """Resolve a2kay's config base: `$A2KAY_CONFIG_HOME`, else the XDG config dir.

    The a2kay-specific `a2kay/<instance>/` derived tree hangs off this base (see
    :class:`~a2kay.core.layout.VaultLayout`), so the base itself is the bare config
    home — no app suffix.
    """
    env = os.environ.get("A2KAY_CONFIG_HOME")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    return Path.home() / ".config"


__all__ = ["default_config_root"]
