"""What a job needs to find and score the projects, companies and people a call may be about (a2kay-cc0s.5, .7).

Shared by ``attribute-calls`` (writes the links the scores settle) and ``write-call-minutes`` (shows the model the ones
they leave tied). The scoring itself is ``core.calls.call_attribution`` and ``core.calls.call_evidence``; this reads the store.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from a2kay.core.calls.call_attribution import KINDS, Known, candidates
from a2kay.core.calls.call_evidence import Evidence, Turn, parse_turns, score

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence

    from a2kay.wire.models import AttachmentResult, EntityRead, EntityRow, FindPage, SearchMode, SearchPage


class _Graph(Protocol):
    def query(self, **kwargs: object) -> FindPage: ...


class CandidateContext(Protocol):
    """Only the job surface used to find and score a call's candidates."""

    @property
    def graph(self) -> _Graph: ...
    def read(self, *, ref: str, section: str | None = None) -> EntityRead: ...
    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult: ...
    def search(self, query: str, *, kinds: Sequence[str] | None = None, mode: SearchMode = ..., limit: int = ...) -> SearchPage: ...


PAGE = 200
_SEARCH_CHARS = 500
_PER_KIND = 5


def paged(ctx: CandidateContext, **query: object) -> list[EntityRow]:
    rows: list[EntityRow] = []
    cursor: str | None = None
    while True:
        page = ctx.graph.query(limit=PAGE, cursor=cursor, **query)
        rows.extend(page.items)
        cursor = page.next_cursor
        if not cursor:
            return rows


def known_targets(ctx: CandidateContext) -> list[Known]:
    found: list[Known] = []
    for kind in KINDS:
        for row in paged(ctx, type_=kind, fields=["aliases"]):
            aliases = (row.fields or {}).get("aliases")
            listed: list[object] = list(aliases) if isinstance(aliases, (list, tuple)) else []
            found.append(
                Known(
                    row.ref, row.title or row.ref.split("/", 1)[1], aliases if isinstance(aliases, str) else tuple(str(a) for a in listed)
                )
            )
    return found


def call_turns(ctx: CandidateContext, held: EntityRead) -> list[Turn]:
    transcripts = [a for a in held.meta.attachments if a.role == "transcript"]
    if not transcripts:
        return []
    data = ctx.attachment(ref=held.ref, name=transcripts[-1].name).bytes
    return parse_turns(data.decode("utf-8", errors="replace")) if data else []


def _search(ctx: CandidateContext, per_kind: int) -> Callable[[str, str], list[str]]:
    def search(text: str, kind: str) -> list[str]:
        return [hit.ref for hit in ctx.search(text[:_SEARCH_CHARS], kinds=[kind], limit=per_kind).items]

    return search


def score_call(ctx: CandidateContext, held: EntityRead, known: list[Known], skip: Collection[str] = ()) -> list[Evidence]:
    """The evidence for every candidate of one call (title hits first), leaving out the refs in ``skip``."""
    turns = call_turns(ctx, held)
    titled = held.fields.get("event_title")
    event_title = titled if isinstance(titled, str) else None
    opening = " ".join(turn.text for turn in turns)
    people = [k for k in known if k.ref.startswith("person/")]
    by_ref = {k.ref: k for k in known}
    search = _search(ctx, _PER_KIND)
    found = [c for c in candidates(event_title=event_title, opening=opening, known=known, search=search) if c.ref not in skip]
    return [score(by_ref[c.ref], event_title=event_title, turns=turns, rivals=people) for c in found if c.ref in by_ref]
