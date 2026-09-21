"""a2kay-native verb derivation — the three fields the FastMCP path reads.

a2kay's server composition reads exactly three things off each router verb: its
canonical ``name``, the network ``surfaces`` it is exposed on (``expose``), and the
bound callable ``fn``. This derives those — and only those — over a2kay's own
``router.tools`` tuples.

The name-override and the mounted surfaces are read from the ``@read/@write/@list_``
verb marker behind :func:`_marker_fields`; everything else (``router.slug``,
``router.tools``, ``fn.__name__``) is read directly off the router.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from a2kay.routers._base import VERB_MARKER_ATTR

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(frozen=True)
class VerbDescriptor:
    """The minimal verb identity a2kay's FastMCP composition needs.

    Deliberately three fields — no wire-params, lazy-params, encoding plan, or
    report type: a2kay verbs take every dependency via ``self`` (constructor
    injection), so the composition needs no DI resolution.
    """

    name: str
    expose: tuple[str, ...]
    fn: Callable[..., Any]


def _marker_fields(raw: Any) -> tuple[str | None, tuple[str, ...]]:
    """``(name-override, mounted-surfaces-incl-cli)`` off the a2kay verb marker.

    Reads the :class:`~a2kay.routers._base.VerbMarker` the ``@read/@write/@list_``
    decorators stamp (``canonical_name_override`` and ``expose`` — the mounted
    surfaces including ``cli``). A verb with no marker (not expected under current
    routers) degrades to the default: no override, mounted on ``mcp``/``api``.
    """
    marker = getattr(raw, VERB_MARKER_ATTR, None)
    if marker is None:
        return None, ("mcp", "api")
    return marker.canonical_name_override, marker.expose


def derive_descriptors(router: Any) -> list[VerbDescriptor]:
    """Every verb a2kay declares on ``router.tools``, as ``(name, expose, bound fn)``.

    * ``name`` = the decorator's ``canonical_name_override`` if set, else
      ``f"{router.slug}_{leaf}"`` — a2kay verbs always live under a router, so the
      slug is always applied absent an override. ``leaf`` is the Python method name,
      and a trailing underscore is preserved (``list_`` would derive ``entity_list_``).
    * ``expose`` = the mounted network surfaces minus ``cli``, in the fixed
      ``mcp, api`` order (the marker's ``expose`` is already emitted in
      ``mcp, api, cli`` order, so filtering preserves it). a2kay's
      ``_descriptors_for`` keeps a verb for a surface iff it is in here.
    * ``fn`` = the method bound to this router instance (closes over its stores), so
      it is directly registrable as a FastMCP tool body.
    """
    out: list[VerbDescriptor] = []
    for raw in router.tools:
        override, mounted = _marker_fields(raw)
        leaf = raw.__name__
        name = override or f"{router.slug}_{leaf}"
        expose = tuple(s for s in mounted if s != "cli")
        out.append(VerbDescriptor(name=name, expose=expose, fn=getattr(router, leaf)))
    return out


def derive_cli_verbs(router: Any) -> list[tuple[str, Callable[..., Any]]]:
    """``(leaf-command-name, bound fn)`` for every verb on ``router.tools``.

    The CLI mounts verbs two-level as ``<slug> <leaf>`` — so unlike
    :func:`derive_descriptors` (which returns the flat ``slug_leaf`` MCP identity),
    the leaf command name is the decorator's ``canonical_name_override`` or the bare
    method name (trailing ``_`` kept, so ``list_`` stays ``list_``). Reads the same
    :func:`_marker_fields` marker seam as :func:`derive_descriptors`.
    """
    out: list[tuple[str, Callable[..., Any]]] = []
    for raw in router.tools:
        override, _mounted = _marker_fields(raw)
        leaf = raw.__name__
        out.append((override or leaf, getattr(router, leaf)))
    return out
