from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path  # noqa: TC003
from typing import TYPE_CHECKING, Annotated

import verbs
from pydantic import Field

from a2kay.app import ROUTER_TYPES
from a2kay.verb_surface import table as verb_table

if TYPE_CHECKING:
    from verb_cli import FlagSpec


@dataclass(frozen=True)
class GlobalOptions:
    """The options every verb takes; they go before or after ``<router> <verb>``."""

    vault: Annotated[Path | None, Field(description="the vault to use (default: $A2KAY_VAULT, else the current folder)")] = None
    config: Annotated[Path | None, Field(description="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")] = None
    instance: Annotated[str, Field(description="the instance whose derived data and lock to use")] = "default"
    json: Annotated[bool, Field(description="print row lists as JSON objects (the default is TSV, as an agent's MCP reply)")] = False

    @property
    def as_json(self) -> bool:
        return self.json


def cli_app() -> verbs.App:
    app = verbs.App("a2kay", version="0")
    for router in ROUTER_TYPES:
        app.include(router, group=router.slug, description=router.group_description)
    return app


def split_name(name: str) -> tuple[str, str]:
    slug, _, leaf = name.partition("_")
    return slug, leaf


def shortcuts_of(app: verbs.App) -> dict[str, tuple[str, str]]:
    from a2kay.mcp.server import agent_name  # noqa: PLC0415

    slugs = {r.slug for r in ROUTER_TYPES}
    out: dict[str, tuple[str, str]] = {}
    for tool in app.build_tools(surface="mcp"):
        spelling = agent_name(tool)
        if spelling not in slugs:
            out.setdefault(spelling, split_name(tool.name))
    return out


async def table() -> tuple[dict[tuple[str, str], list[FlagSpec]], dict[str, tuple[str, str]]]:
    app = cli_app()
    shortcuts = shortcuts_of(app)
    cli = await app.cli(shared=GlobalOptions, shortcuts=shortcuts)
    return {(slug, leaf): group.specs(leaf) for slug, group in cli.groups.items() for leaf in group.verbs}, shortcuts


async def write_verb_table() -> None:
    verb_table.write(*await table())


__all__ = ["GlobalOptions", "cli_app", "shortcuts_of", "split_name", "table", "write_verb_table"]
