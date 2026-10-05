"""a2kay's verb-router framework — the `Router` base and `@read`/`@write`/`@list_` markers.

a2kay's runtime composes on FastMCP and reads only three things off a verb — its
canonical name, its network surfaces, and the bound method — all via
`a2kay.verb_derivation`. So this framework's whole job is to:

  1. anchor the router MRO with a `slug` namespace contract and an inert `__init__`
     (each router does its own dependency wiring, calling bare `super().__init__()`);
  2. stamp each verb with a `VerbMarker` carrying its MCP name, mounted surfaces and MCP hints.

The decorators return the function **unchanged** (a metadata stamp, no wrapping), so
`@audited` and `functools.wraps` name-preservation are undisturbed
— `getattr(router, leaf)` still yields the bound composed method with the marker on it.

The framework is deliberately minimal: tool auto-collection, `bound_tools`,
`router_slug` stamping, enrichers, providers, list-view field sets, tags, and
timeouts are all absent because a2kay's runtime never reads them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, TypeVar, get_args

# The attribute the decorators stamp on a verb; the sole seam `verb_derivation` reads. It is
# defined in `core` so the call context can read a verb's kind too.
from a2kay.core.call_context import VERB_MARKER_ATTR

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.services.audit_middleware import AuditEmitter

#: A surface a verb can mount on. A Literal so a type checker flags a typo at the call site;
#: `_expose` refuses an unknown name at runtime for callers the checker does not see.
Surface = Literal["mcp", "api", "cli"]

_SURFACES: tuple[Surface, ...] = get_args(Surface)

_F = TypeVar("_F", bound="Callable[..., Any]")


@dataclass(frozen=True)
class Hints:
    """The MCP behaviour annotations a verb carries (mcp-wire-v2 D6).

    ``openWorldHint`` is false for every a2kay verb (the vault is a closed world), so it is
    not a field. A read verb is read-only, non-destructive and idempotent by construction;
    a write verb declares its own.
    """

    read_only: bool
    destructive: bool
    idempotent: bool


#: The hints every read and list verb carries.
READ_HINTS = Hints(read_only=True, destructive=False, idempotent=True)
#: A write that adds (create, feedback): repeating it adds again.
ADDS = Hints(read_only=False, destructive=False, idempotent=False)
#: A write that replaces or removes what is there (update, delete).
CHANGES = Hints(read_only=False, destructive=True, idempotent=True)


@dataclass(frozen=True)
class VerbMarker:
    """The verb metadata a2kay reads: kind, MCP name, mounted surfaces, MCP hints.

    `expose` is the mounted surfaces in canonical `mcp, api, cli` order;
    `verb_derivation` strips `cli` for the network surfaces. `kind`
    (read/write/list) does not change derivation; a read or list verb may not write
    to the vault, which the write scope enforces (init-only-vaults D4). `mcp_name`
    renames the verb on MCP only (`find` for the graph router's `query`); the CLI and
    the job spoke keep the leaf (fastmcp-native-composition).
    """

    kind: str
    mcp_name: str | None
    expose: tuple[Surface, ...]
    hints: Hints = READ_HINTS


def _expose(surfaces: tuple[Surface, ...] | None) -> tuple[Surface, ...]:
    """Mounted surfaces for a `surfaces=` argument.

    Omitted → mounted on all three; an explicit tuple → those names in canonical
    order. a2kay only ever *lists* surfaces (there is no unlisted-but-mounted
    state), so this is the full mounted-surfaces set for every a2kay verb. An
    unknown name or an empty tuple raises: either would mount the verb nowhere.
    """
    if surfaces is None:
        return _SURFACES
    unknown = [s for s in surfaces if s not in _SURFACES]
    if unknown:
        msg = f"unknown verb surface(s) {', '.join(map(repr, unknown))}; allowed: {', '.join(map(repr, _SURFACES))}"
        raise ValueError(msg)
    if not surfaces:
        msg = f"surfaces=() mounts the verb on no surface; list at least one of {', '.join(map(repr, _SURFACES))}"
        raise ValueError(msg)
    listed = set(surfaces)
    return tuple(s for s in _SURFACES if s in listed)


def _stamp(fn: _F, marker: VerbMarker) -> _F:
    object.__setattr__(fn, VERB_MARKER_ATTR, marker)
    return fn


def read(*, surfaces: tuple[Surface, ...] | None = None, mcp_name: str | None = None) -> Callable[[_F], _F]:
    """Mark a read verb. `surfaces` restricts where it mounts (default: everywhere)."""

    def deco(fn: _F) -> _F:
        return _stamp(fn, VerbMarker("read", mcp_name, _expose(surfaces)))

    return deco


def write(*, surfaces: tuple[Surface, ...] | None = None, mcp_name: str | None = None, hints: Hints = CHANGES) -> Callable[[_F], _F]:
    """Mark a write verb. `surfaces` restricts where it mounts (default: everywhere);
    `hints` are its MCP annotations (default: it changes what is there)."""

    def deco(fn: _F) -> _F:
        return _stamp(fn, VerbMarker("write", mcp_name, _expose(surfaces), hints))

    return deco


def list_(*_fields: str, surfaces: tuple[Surface, ...] | None = None, mcp_name: str | None = None) -> Callable[[_F], _F]:
    """Mark a list verb.

    The positional `_fields` are legacy list-view column names for field
    projection; a2kay's FastMCP list-view derives columns from the row model, so they
    are accepted for call-compatibility and intentionally unused here.
    """

    def deco(fn: _F) -> _F:
        return _stamp(fn, VerbMarker("list", mcp_name, _expose(surfaces)))

    return deco


class Router:
    """Base for a2kay's verb routers — an MRO anchor with a `slug` namespace contract.

    Deliberately inert: each router declares its verbs in a `tools` tuple (read by
    `verb_derivation`), marks them with `@read`/`@write`/`@list_`, and does all
    dependency wiring in its own `__init__`. The base neither collects nor binds verbs
    — a2kay's runtime reads `router.tools` / `router.slug` directly.
    """

    slug: str

    #: The `@audited` emitter, injected by app wiring. Declared here so every router
    #: shares one typed DI contract instead of six untyped `self.audit = None` lines;
    #: `audited` reads it off `self` and no-ops when it is absent (CLI / unit tests).
    audit: AuditEmitter | None = None

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        # a2kay routers call bare super().__init__(); the base has nothing to wire.
        pass
