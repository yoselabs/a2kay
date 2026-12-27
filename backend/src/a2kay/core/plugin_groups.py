"""What each kind group is for, from the plugins' manifests (ADR 0068).

A kind says its ``group:`` (``record``, ``work``); the plugin that ships kinds says in its ``plugin.yml`` what each
group means, in the order ``intro``'s first screen lists them. Read from the installed a2kay, like the plugins'
rules (ADR 0056), never copied into a vault: a group's line changed here reaches every vault on the next release.
"""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.vault.constitution import KERNEL_PLUGIN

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
            for group, about in cast("dict[object, object]", declared).items():
                out.setdefault(str(group), str(about))
    return out


__all__ = ["PluginMetadata", "plugin_groups", "plugin_manifests"]


class PluginMetadata(BaseModel):
    """Installed plugin discovery declarations, shared with the existing group metadata."""

    model_config = ConfigDict(frozen=True, extra="ignore")
    description: str = ""
    guidance: str = ""
    read_guidance: str = ""
    write_guidance: str = ""
    groups: dict[str, str] = Field(default_factory=dict)
    kinds: tuple[str, ...] = ()

    def guidance_for(self, purpose: Literal["read", "write", "both"]) -> list[str]:
        """Applicable read/write instructions once, including their union for both."""
        return list(
            dict.fromkeys(
                g
                for g in (
                    self.read_guidance if purpose != "write" else "",
                    (self.write_guidance or self.guidance) if purpose != "read" else "",
                )
                if g
            )
        )


def plugin_manifests(plugins: Collection[str], marker: Path | None = None) -> dict[str, PluginMetadata]:
    """Bundled manifests plus explicit installed metadata in the marker's ``catalog`` mapping.

    Unknown or malformed metadata never hides registered definitions: discovery gives them
    an explicit unclaimed branch. Only installed plugin names may contribute metadata.
    """
    found: dict[str, PluginMetadata] = {}
    for name in sorted(plugins):
        path = _manifest(name)
        if path.is_file():
            try:
                found[name] = PluginMetadata.model_validate(_YAML.load(path.read_text(encoding="utf-8")))
            except (OSError, UnicodeError, YAMLError, ValidationError):
                continue
    if marker is not None and marker.is_file():
        try:
            raw: object = _YAML.load(marker.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, YAMLError):
            return found
        catalog = cast("dict[str, object]", raw).get("catalog") if isinstance(raw, dict) else None
        for name, metadata in cast("dict[str, object]", catalog).items() if isinstance(catalog, dict) else ():
            if name in plugins:
                try:
                    found[name] = PluginMetadata.model_validate(metadata)
                except ValidationError:
                    continue
    return found
