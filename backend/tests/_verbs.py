"""The verbs of a composition as plain records, read from the one `verbs.App` the servers are built from."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import verbs

from a2kay.mcp.server import agent_name, build_app
from a2kay.routers._base import Router

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.app import Components


@dataclass(frozen=True)
class Verb:
    """One declared verb: its registry name (``entity_read``), the agent's name, the surfaces it is on, its bound method."""

    name: str
    mcp_name: str
    expose: tuple[str, ...]
    fn: Callable[..., object]
    read_only: bool
    destructive: bool
    idempotent: bool
    group: str | None


def verbs_of(source: Components | Router | type[Router], router: Router | None = None) -> list[Verb]:
    """Every verb of ``source`` (a composition, or one router alone), or of ``router`` in it, with its network surfaces."""
    if isinstance(source, Router) or (isinstance(source, type) and issubclass(source, Router)):
        app = verbs.App("t", version="0")
        app.include(source, group=source.slug)
        router = None
    else:
        assert not isinstance(source, Router | type)
        app = build_app(source)
    out: list[Verb] = []
    for tool in app.build_tools():
        group = verbs.group_of(tool)
        if router is not None and group != router.slug:
            continue
        note = tool.annotations
        assert note is not None
        surfaces = {t.removeprefix("surface:") for t in tool.tags if t.startswith("surface:")}
        out.append(
            Verb(
                name=tool.name,
                mcp_name=agent_name(tool),
                expose=tuple(s for s in ("mcp", "api") if s in surfaces),
                fn=tool.fn,  # type: ignore[attr-defined]
                read_only=bool(note.readOnlyHint),
                destructive=bool(note.destructiveHint),
                idempotent=bool(note.idempotentHint),
                group=group,
            )
        )
    return out


def cli_verbs(router: type[Router]) -> list[tuple[str, Callable[..., object]]]:
    """``(leaf, fn)`` of every verb of ``router``: what the CLI lists under its slug."""
    return [(v.name.removeprefix(f"{router.slug}_"), v.fn) for v in verbs_of(router)]
