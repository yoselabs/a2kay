"""Where a2kay's machine-local config tree lives, and the one move it has made.

Substrate, not a service: these three functions read two environment variables and
relocate a directory. They sat in ``services/ontology_store`` because the ontology was
the first thing to need a config root, which meant ``core.layout`` — the module every
path resolves through — imported a service to find out where ``~/.config`` is.

Per ADR 0011 the per-instance tree is ``<config root>/a2kay/<instance>/``; the root
itself is the bare config home, with no app suffix.
"""

from __future__ import annotations

import os
import shutil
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


def legacy_config_root() -> Path:
    """The pre-eviction config base, when a2kay's derived tree lived under an
    a2kit-named home (`$A2KIT_CONFIG_HOME`, else `$XDG_CONFIG_HOME/a2kit`, else
    `~/.config/a2kit`). Used only by the one-time :func:`migrate_legacy_config` move.
    """
    env = os.environ.get("A2KIT_CONFIG_HOME")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "a2kit"
    return Path.home() / ".config" / "a2kit"


def migrate_legacy_config(config_root: Path) -> Path | None:
    """One-time relocation of a2kay's derived tree out of the old a2kit-named home.

    Both the old and new layouts keep the data under a `a2kay/` namespace dir, so this
    moves ``<legacy_root>/a2kay`` → ``<config_root>/a2kay`` (carrying the instance
    DuckDBs, registry, trust). Guarded: only when the source exists, the destination
    does not, and they differ — so it runs at most once and never clobbers new data.
    Returns the destination it moved to, else ``None``.
    """
    src = legacy_config_root() / "a2kay"
    dst = config_root / "a2kay"
    if not src.exists() or dst.exists() or src.resolve() == dst.resolve():
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return dst


__all__ = ["default_config_root", "legacy_config_root", "migrate_legacy_config"]
