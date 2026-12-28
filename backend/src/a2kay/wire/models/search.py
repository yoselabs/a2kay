from __future__ import annotations

from typing import ClassVar, Literal

from page_tsv import Page
from pydantic import BaseModel

from a2kay.wire.models.lean import Lean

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
    match: SearchMatch | None = None
    hits: int | None = None


class SearchPage(Page[SearchHit]):
    total: int | None = None
