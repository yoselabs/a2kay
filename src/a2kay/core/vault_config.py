"""The vault's own settings: ``.a2kay/config.yml`` (ADR 0042 item 14).

Portable with the vault, written by the owner, read by the engine. Every key is optional;
a vault with no file, or an empty one, has the defaults. A key this version does not know
is left alone, so a newer vault opens in an older a2kay.

``root`` names the vault's one root project, ``project/<slug>``. A vault that sets it is a
repo vault in the sense that matters for placement: it holds exactly one project, the root,
which carries the description and the one-off facts, and the kinds that live under a project
nest under it.

``owner`` names the person who is the vault's owner, ``person/<slug>``: the one ``decided_by: owner``
meant before a decision named a person (the vault migration reads it).

``engine_constitution: false`` leaves a2kay's own constitution out of ``intro`` (ADR 0042 item 12).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from pathlib import Path

#: The kind a root names, and the slug that follows it.
ROOT_KIND = "project"
OWNER_KIND = "person"
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_ROOT = re.compile(rf"^{ROOT_KIND}/{_SLUG}$")
_OWNER = re.compile(rf"^{OWNER_KIND}/{_SLUG}$")

_yaml = YAML(typ="safe")


class VaultConfig(BaseModel):
    """What the owner has set for this vault; the defaults are a vault with no root."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    root: str | None = None
    owner: str | None = None
    engine_constitution: bool = True

    @field_validator("root")
    @classmethod
    def _root_names_a_project(cls, value: str | None) -> str | None:
        if value is not None and not _ROOT.match(value):
            msg = f"root must name a project as {ROOT_KIND}/<slug> (lowercase, hyphens), not {value!r}"
            raise ValueError(msg)
        return value

    @field_validator("owner")
    @classmethod
    def _owner_names_a_person(cls, value: str | None) -> str | None:
        if value is not None and not _OWNER.match(value):
            msg = f"owner must name a person as {OWNER_KIND}/<slug> (lowercase, hyphens), not {value!r}"
            raise ValueError(msg)
        return value

    @property
    def root_id(self) -> str | None:
        """The root project's id (its slug), or ``None`` when the vault names no root."""
        return None if self.root is None else self.root.split("/", 1)[1]


def config_path(vault_root: Path) -> Path:
    """Where the vault's settings live."""
    return vault_root / ".a2kay" / "config.yml"


def read_vault_config(vault_root: Path) -> VaultConfig:
    """The settings of the vault at ``vault_root``; the defaults when it has none. A malformed file is refused, naming it."""
    path = config_path(vault_root)
    if not path.is_file():
        return VaultConfig()
    try:
        raw: Any = _yaml.load(path.read_text(encoding="utf-8"))
    except YAMLError as exc:
        msg = f"{path.name}: not valid YAML ({exc})"
        raise InvalidArgumentError(msg, details={"argument": path.name}) from exc
    if raw is None:
        return VaultConfig()
    if not isinstance(raw, dict):
        msg = f"{path.name}: expected a mapping of settings, got {type(raw).__name__}"
        raise InvalidArgumentError(msg, details={"argument": path.name})
    try:
        return VaultConfig.model_validate(raw)
    except ValidationError as exc:
        reasons = "; ".join(str(e["ctx"]["error"]) if "ctx" in e else f"{e['loc'][0]}: {e['msg']}" for e in exc.errors())
        msg = f"{path.name}: {reasons}"
        raise InvalidArgumentError(msg, details={"argument": path.name}) from exc


__all__ = ["OWNER_KIND", "ROOT_KIND", "VaultConfig", "config_path", "read_vault_config"]
