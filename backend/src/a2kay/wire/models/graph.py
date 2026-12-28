from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class EdgeRow(BaseModel):
    """One edge for ``graph.edges`` — opts items into page-tsv encoding."""

    source_uri: str
    edge_type: str
    target_uri: str | None = None
    text: str
    origin: str


class RecentRow(BaseModel):
    """One entity for ``graph.recent``: when it was made and last written, and which it is.

    ``change`` is ``new`` for an entity written once and ``changed`` once it was written again.
    """

    ref: str = Field(min_length=1)
    type: str
    title: str | None = None
    change: Literal["new", "changed"]
    created: str | None = None
    updated: str | None = None


class WalkEdge(BaseModel):
    source_uri: str
    target_uri: str | None = None
    edge_type: str


class WalkResult(BaseModel):
    nodes: list[str] = []
    titles: dict[str, str] = {}
    edges: list[WalkEdge] = []
    truncated: bool = False


class OverviewResult(WalkResult):
    """A `WalkResult` for the owner's graph, plus the day each entity happened, so a page can replay the vault in time."""

    dates: dict[str, str] = {}


class ActivityResult(BaseModel):
    """The vault's shape for a dashboard: entities per kind, and per kind what happened per day (the last year) and per month."""

    kinds: dict[str, int] = {}
    days: dict[str, dict[str, int]] = {}
    months: dict[str, dict[str, int]] = {}


class KindPair(BaseModel):
    """References from one kind to another: how many point from ``source`` entities to ``target`` ones (inline items as their file)."""

    source: str
    target: str
    count: int


class KindLinksResult(BaseModel):
    """The vault's map for the owner: every pair of kinds that reference each other, with the number of references."""

    links: list[KindPair] = []
    alone: dict[str, int] = {}


class BrokenRefRow(BaseModel):
    source_uri: str
    link_text: str | None = None
    reason: str = "not_found"
    candidates: list[str] = []


class MentionClusterRow(BaseModel):
    """One `(source type, target type)` pair that recurs in prose but is not modelled.

    `coverage` is how much of the source type does it; `per_source` is how many
    targets each one names. Both are reported because a missing field is the
    combination — high coverage with `per_source` near 1 — and either alone
    describes ordinary prose just as well.
    """

    source_type: str
    target_type: str
    sources: int
    of_type: int
    coverage: float
    mentions: int
    per_source: float


class SchemaFindingRow(BaseModel):
    type: str
    check: str
    reason: str
    severity: str = "warn"


class ValidateVaultReport(BaseModel):
    broken_refs: list[BrokenRefRow] = []
    schema_findings: list[SchemaFindingRow] = []
    summary: dict[str, int] = {}
    missing: dict[str, dict[str, int]] = {}
    dependency_mismatches: list[str] = []
