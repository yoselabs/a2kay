"""``search``: the hits a spoke or the CLI gets, and how they were ranked."""

from __future__ import annotations

from typing import ClassVar, Literal

from page_tsv import Page
from pydantic import BaseModel

from a2kay.wire.models.lean import Lean

#: How ``search`` ranks: ``hybrid`` fuses keyword and embedding hits; ``lex`` is keyword
#: only, and never loads the embedding model.
SearchMode = Literal["hybrid", "lex"]


SearchMatch = Literal["name", "text", "partial", "related"]


class SearchHit(Lean, BaseModel):
    """One entity a spoke or CLI ``search`` found (ADR 0023, mcp-wire-v2 D16).

    Named by ``ref``. ``score`` is the fused rank the evidence job reads; agents never see
    it (their search is ``find(text=…)``). ``match`` is unset for ``mode="lex"``.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("title", "match", "hits")

    ref: str
    type: str
    title: str | None = None
    snippet: str
    score: float
    #: Which kind of match this is: the query IS its name (ref, id, title, alias), every
    #: word and exact term occurs in it (`text`), or it is only similar (`related`).
    match: SearchMatch | None = None
    #: Matching passages in this entity (text tier).
    hits: int | None = None


class SearchPage(Page[SearchHit]):
    """One hit per entity, best first. ``total`` counts the name and text matches,
    however many ``limit`` kept; the related tail is never counted."""

    total: int | None = None
