from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal, cast

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from pathlib import Path

ROOT_KIND = "project"
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_ROOT = re.compile(rf"^{ROOT_KIND}/{_SLUG}$")

_yaml = YAML(typ="safe")


class VaultConfig(BaseModel):
    """What the owner has set for this vault; the defaults are a vault with no root."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    root: str | None = None
    storage: Literal["git", "repo", "icloud", "dropbox", "syncthing"] = "git"
    agent_access: Literal["mcp", "files"] | None = None
    embed_skip: tuple[str, ...] = ()
    sensitivity: Literal["on", "off"] = "off"

    @field_validator("sensitivity", mode="before")
    @classmethod
    def _sensitivity_is_on_or_off(cls, value: object) -> object:
        if value is None:
            return "off"
        if isinstance(value, bool):
            return "on" if value else "off"
        return value

    @field_validator("root")
    @classmethod
    def _root_names_a_project(cls, value: str | None) -> str | None:
        if value is not None and not _ROOT.match(value):
            msg = f"root must name a project as {ROOT_KIND}/<slug> (lowercase, hyphens), not {value!r}"
            raise ValueError(msg)
        return value

    @field_validator("embed_skip", mode="before")
    @classmethod
    def _skip_is_a_list_of_kinds(cls, value: object) -> object:
        if value is None:
            return ()
        if isinstance(value, (list, tuple)) and all(isinstance(k, str) and k for k in cast("list[object] | tuple[object, ...]", value)):
            return tuple(value)
        msg = "embed_skip must be a list of kind names"
        raise ValueError(msg)

    @property
    def sensitivity_on(self) -> bool:
        return self.sensitivity == "on"

    @property
    def mcp_only(self) -> bool:
        return self.agent_access == "mcp" if self.agent_access is not None else self.storage != "repo"

    @property
    def root_id(self) -> str | None:
        return None if self.root is None else self.root.split("/", 1)[1]


def config_path(vault_root: Path) -> Path:
    return vault_root / ".a2kay" / "config.yml"


def read_vault_config(vault_root: Path) -> VaultConfig:
    path = config_path(vault_root)
    if not path.is_file():
        return VaultConfig()
    try:
        raw: object = _yaml.load(path.read_text(encoding="utf-8"))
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
        reasons = "; ".join(str(e["ctx"]["error"]) if "error" in e.get("ctx", {}) else f"{e['loc'][0]}: {e['msg']}" for e in exc.errors())
        msg = f"{path.name}: {reasons}"
        raise InvalidArgumentError(msg, details={"argument": path.name}) from exc


__all__ = ["ROOT_KIND", "VaultConfig", "config_path", "read_vault_config"]
