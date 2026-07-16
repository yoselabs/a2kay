"""a2kay-native verb derivation — the three fields the FastMCP path reads.

Replaces a2kit's ``_build_descriptors`` for :func:`a2kay.fastmcp_server._descriptors_for`
(sunset-a2kit-dependency Phase 6a). a2kay's server composition reads exactly three
things off each router verb: its canonical ``name``, the network ``surfaces`` it is
exposed on (``expose``), and the bound callable ``fn``. This reproduces those — and
only those — over a2kay's own ``router.tools`` tuples, so the FastMCP path no longer
calls into a2kit's descriptor machinery (name/expose/return-type/encoding-plan).

The two fields still sourced from the a2kit decorator marker — the name-override
and the mounted surfaces — are read behind :func:`_marker_fields`, the one seam
Phase 7 repoints when the 45 ``@a2kit.read/write/list_`` decorators become an
a2kay-owned marker. Everything else (``router.slug``, ``router.tools``,
``fn.__name__``) is already a2kay's own, so the derivation formulas here are final.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(frozen=True)
class VerbDescriptor:
    """The minimal verb identity a2kay's FastMCP composition needs.

    Deliberately three fields — not a2kit's wider ``ToolDescriptor`` (wire-params,
    lazy-params, encoding plan, report type): a2kay verbs take every dependency via
    ``self`` (constructor injection), so the composition needs no DI resolution.
    """

    name: str
    expose: tuple[str, ...]
    fn: Callable[..., Any]


def _marker_fields(raw: Any) -> tuple[str | None, tuple[str, ...]]:
    """``(name-override, mounted-surfaces-incl-cli)`` off the verb decorator marker.

    The one a2kit-coupled seam in this module: it reads the ``_a2kit`` meta the
    ``@a2kit.read/write/list_`` decorators stamp (``extras.canonical_name_override``
    and ``extras.expose`` — the mounted surfaces including ``cli``). Phase 7 swaps
    the decorators for an a2kay-owned marker and repoints exactly this function; the
    derivation in :func:`derive_descriptors` is unchanged. A verb with no marker
    (not expected under current routers) degrades to a2kit's own default: no
    override, mounted on ``mcp``/``api``.
    """
    meta = getattr(raw, "_a2kit", None)
    if meta is None:
        return None, ("mcp", "api")
    return meta.extras.canonical_name_override, tuple(meta.extras.expose)


def derive_descriptors(router: Any) -> list[VerbDescriptor]:
    """Every verb a2kay declares on ``router.tools``, as ``(name, expose, bound fn)``.

    * ``name`` = the decorator's ``canonical_name_override`` if set, else
      ``f"{router.slug}_{leaf}"`` — a2kay verbs always live under a router, so the
      slug is always applied absent an override. ``leaf`` is the Python method name,
      so ``list_`` derives ``entity_list_`` (trailing underscore preserved).
    * ``expose`` = the mounted network surfaces minus ``cli`` — the exact set
      a2kit's descriptor exposed, in the fixed ``mcp, api`` order (``extras.expose``
      is already emitted in ``mcp, api, cli`` matrix order, so filtering preserves
      it). a2kay's ``_descriptors_for`` keeps a verb for a surface iff it is in here.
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
    :func:`_marker_fields` seam — the one place Phase 7 repoints to the a2kay marker
    — so the CLI module itself stays a2kit-free.
    """
    out: list[tuple[str, Callable[..., Any]]] = []
    for raw in router.tools:
        override, _mounted = _marker_fields(raw)
        leaf = raw.__name__
        out.append((override or leaf, getattr(router, leaf)))
    return out
