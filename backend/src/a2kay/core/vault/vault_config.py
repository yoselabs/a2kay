"""The vault's own settings: ``.a2kay/config.yml`` (ADR 0042 item 14).

Portable with the vault, written by the owner, read by the engine. Every key is optional;
a vault with no file, or an empty one, has the defaults. A key this version does not know
is left alone, so a newer vault opens in an older a2kay.

``root`` names the vault's one root project, ``project/<slug>``. A vault that sets it is a
repo vault in the sense that matters for placement: it holds exactly one project, the root,
which carries the description and the one-off facts, and the kinds that live under a project
nest under it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal, cast

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from pathlib import Path

#: The kind a root names, and the slug that follows it.
ROOT_KIND = "project"
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_ROOT = re.compile(rf"^{ROOT_KIND}/{_SLUG}$")

_yaml = YAML(typ="safe")


class VaultConfig(BaseModel):
    """What the owner has set for this vault; the defaults are a vault with no root."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    root: str | None = None
    #: How the vault keeps its history (ADR 0046 section 5); `git` unless the vault says otherwise.
    storage: Literal["git", "repo", "icloud", "dropbox", "syncthing"] = "git"
    #: Whether agents may open the vault's files (`files`) or only reach it through MCP (`mcp`, ADR 0046 section 2);
    #: unset means `mcp`, except for a vault inside a repository, whose files an agent works with anyway.
    agent_access: Literal["mcp", "files"] | None = None
    #: Kinds whose notes are never embedded (searched by words only); default none (ADR 0073 clause 4). Read at start.
    embed_skip: tuple[str, ...] = ()
    #: Whether private and restricted content is withheld from a call (ADR 0077); `off` unless the vault turns it on.
    #: The marks in files are untouched either way. Read at start.
    sensitivity: Literal["on", "off"] = "off"

    @field_validator("sensitivity", mode="before")
    @classmethod
    def _sensitivity_is_on_or_off(cls, value: object) -> object:
        # YAML 1.1 spells on/off as booleans; both spellings mean the same here, and an empty key is the default.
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
        """Whether the vault enforces sensitivity (withholds private and restricted content)."""
        return self.sensitivity == "on"

    @property
    def mcp_only(self) -> bool:
        """Whether agents reach the vault only through MCP; the machine's guard (``a2kay knowledge``) is generated from it."""
        return self.agent_access == "mcp" if self.agent_access is not None else self.storage != "repo"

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
