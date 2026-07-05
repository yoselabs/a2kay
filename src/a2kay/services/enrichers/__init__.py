"""The read-enricher seam (surface-hardening D5/D6).

A first-party, read-only, field-keyed pipeline that populates the ``meta`` envelope
on ``entity.read``. Enrichers are **package code only** — never vault-supplied (a
vault plugin would be RCE) — and **pure**: each is handed an :class:`EnrichContext`
(already-read doc + graph views, no writer) and returns data only. The pipeline runs
only enrichers whose declared ``fields`` intersect the entity's frontmatter keys and
shallow-merges their dict outputs under ``meta``.

This is the seam B2 ``attachment-projection`` attaches to: it registers a
projection-status enricher as the second registration on the same protocol. The
first shipped enricher is :data:`ATTACHMENTS_ENRICHER`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from a2kay.core.frontmatter_io import Document
    from a2kay.services.graph_store import GraphStore


@dataclass(frozen=True)
class EnrichContext:
    """The read-only view handed to every enricher (surface-hardening D5).

    Carries what an enricher may read — the already-read entity ``doc`` (frontmatter
    + body), the ``graph`` store for read-only lookups, and the entity's identity —
    and deliberately **no writer**. Frozen so an enricher cannot mutate the context
    itself. Purity is by construction: there is no write path to reach from here.
    """

    type_: str
    id_: str
    doc: Document
    graph: GraphStore
    uri: str


@runtime_checkable
class Enricher(Protocol):
    """A first-party read-side augmentation, keyed by the frontmatter field(s) it
    consumes. The pipeline invokes :meth:`enrich` only when at least one declared
    field is present on the entity. ``enrich`` MUST be pure — read the context, return
    a dict; no writes, no side effects."""

    fields: tuple[str, ...]

    def enrich(self, ctx: EnrichContext) -> dict[str, Any]: ...


def run_enrichers(ctx: EnrichContext, enrichers: list[Enricher]) -> dict[str, Any]:
    """Run the field-intersecting enrichers and shallow-merge their outputs.

    An enricher runs only when at least one of its declared ``fields`` is present in
    the entity's frontmatter keys; its dict output is shallow-merged into the outer
    ``meta`` envelope (later enrichers win on a key collision). Pure: reads the
    context, writes nothing. Returns ``{}`` when nothing contributes.
    """
    present = set(ctx.doc.frontmatter)
    meta: dict[str, Any] = {}
    for enricher in enrichers:
        if present.intersection(enricher.fields):
            meta.update(enricher.enrich(ctx))
    return meta


class _AttachmentsEnricher:
    """Surface an entity's raw attachments on read (surface-hardening D6).

    Keyed on the ``attachments`` frontmatter field; emits
    ``meta["attachments"] = {count, has_raw, names}``. Read-only: reads the already-
    read frontmatter, no I/O. The first registration on the pipeline; B2 adds the
    projection-status enricher as the second on the same protocol.
    """

    fields: tuple[str, ...] = ("attachments",)

    def enrich(self, ctx: EnrichContext) -> dict[str, Any]:
        entries = ctx.doc.frontmatter.get("attachments") or []
        names = [str(e.get("name")) for e in entries if isinstance(e, dict) and e.get("name")]
        return {"attachments": {"count": len(names), "has_raw": bool(names), "names": names}}


ATTACHMENTS_ENRICHER: Enricher = _AttachmentsEnricher()

# The package-registered enricher set (surface-hardening D5/D6). B2 appends the
# projection-status enricher here. Never populated from vault files.
DEFAULT_ENRICHERS: list[Enricher] = [ATTACHMENTS_ENRICHER]


__all__ = [
    "ATTACHMENTS_ENRICHER",
    "DEFAULT_ENRICHERS",
    "EnrichContext",
    "Enricher",
    "run_enrichers",
]
