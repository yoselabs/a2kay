"""What each kind group is for, from the plugins' manifests (ADR 0067).

A kind says its ``group:`` (``record``, ``work``); the plugin that ships kinds says in its ``plugin.yml`` what each
group means, in the order ``intro``'s first screen lists them. Read from the installed a2kay, like the plugins'
rules (ADR 0056), never copied into a vault: a group's line changed here reaches every vault on the next release.
"""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.constitution import KERNEL_PLUGIN

if TYPE_CHECKING:
    from collections.abc import Collection

_YAML = YAML(typ="safe")


def _manifest(plugin: str) -> Path:
    return Path(str(files("a2kay.bootstrap"))) / "plugins" / plugin / "plugin.yml"


def plugin_groups(plugins: Collection[str]) -> dict[str, str]:
    """Group name to its one line, over the installed ``plugins``, in declaration order.

    The kernel comes first (every plugin builds on it) and its line wins; a plugin with no manifest, one that
    declares no ``groups``, or one a2kay does not bundle adds nothing.
    """
    out: dict[str, str] = {}
    for name in sorted(plugins, key=lambda n: (n != KERNEL_PLUGIN, n)):
        path = _manifest(name)
        if not path.is_file():
            continue
        try:
            raw = _YAML.load(path.read_text(encoding="utf-8"))
        except YAMLError:
            continue
        declared = raw.get("groups") if isinstance(raw, dict) else None
        if isinstance(declared, dict):
            for group, about in cast("dict[Any, Any]", declared).items():
                out.setdefault(str(group), str(about))
    return out


__all__ = ["plugin_groups"]
