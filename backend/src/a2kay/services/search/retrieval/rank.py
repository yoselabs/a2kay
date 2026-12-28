from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal, cast

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.services.asks import ASK_KIND

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from a2kay.services.search.query import Tiers

UNSEARCHED = frozenset({ASK_KIND})
ENTITY_PREFIX = "kay://entity/"

Tier = Literal["name", "text", "partial", "related"]
_TIER_RANK: dict[str, int] = {"name": 0, "text": 1, "partial": 2, "related": 3}


@dataclass(frozen=True)
class Match:
    """How a text query reached one entity: its tier, its score in that tier (higher first),
    a name's folded title (names of one score read alphabetically), its best chunks (best
    first), and how many of its chunks matched (the text tier only).
    """

    uri: str
    tier: Tier
    score: float = 0.0
    label: str = ""
    cids: tuple[int, ...] = ()
    hits: int | None = None
    band: int | None = None
    missing: tuple[str, ...] = ()
    weak: bool = False

    @property
    def rank(self) -> int:
        return _TIER_RANK[self.tier] if self.band is None else self.band

    @property
    def key(self) -> tuple[int, float, str, str]:
        return (self.rank, -self.score, self.label, self.uri)


@dataclass(frozen=True)
class Ranked:
    """The exact tiers of one text query, ranked: one match per entity, filtered and admitted
    only. ``withheld`` counts the private matches the caller is not shown (D7, D8). Every
    field of a page is derived from this one value.
    """

    matches: tuple[Match, ...]
    withheld: int = 0
    withheld_kinds: tuple[tuple[str, int], ...] = ()
    named: tuple[tuple[str, str], ...] = ()

    @classmethod
    def of(cls, matches: Iterable[Match], *, withheld: int, kinds: Iterable[str] = (), named: Iterable[tuple[str, str]] = ()) -> Ranked:
        counted = sorted(Counter(kinds).items())
        return cls(tuple(sorted(matches, key=lambda m: m.key)), withheld, tuple(counted), tuple(named))

    def uris(self) -> list[str]:
        return [m.uri for m in self.matches]

    def by_uri(self) -> dict[str, Match]:
        return {m.uri: m for m in self.matches}


@dataclass(frozen=True)
class Window:
    """One page cut from a :class:`Ranked`: its matches and the cursor to the next."""

    matches: tuple[Match, ...]
    after: tuple[object, str] | None


def cut_window(ranked: Ranked, *, after: tuple[object, str] | None, limit: int, fills: bool, head: str = "") -> Window:
    start = 0
    if after is not None:
        rank_, score, label, anchor = _resume(after)
        now = next((i for i, m in enumerate(ranked.matches) if m.uri == anchor), None)
        if now is not None and ranked.matches[now].rank == rank_:
            start = now + 1
        else:
            start = next((i for i, m in enumerate(ranked.matches) if m.key > (rank_, -score, label, anchor)), len(ranked.matches))
    rest = ranked.matches[start:]
    page = rest[:limit]
    if len(rest) > limit and page:
        last = page[-1]
        value: list[object] = [last.rank, last.score, last.label, fills]
        if fills:
            value.append(head)
        return Window(page, (value, last.uri))
    return Window(page, None)


def blend(base: Ranked, head: Sequence[Match]) -> Ranked:
    shown = {m.uri for m in head}
    names = [m for m in base.matches if m.tier == "name"]
    ranked = [replace(m, band=1, score=float(len(head) - i)) for i, m in enumerate(head)]
    after = [replace(m, band=2) for m in base.matches if m.tier == "text" and m.uri not in shown]
    return Ranked.of([*names, *ranked, *after], withheld=base.withheld, named=base.named)


def lead_with_a_match(head: tuple[Match, ...], base: Ranked, limit: int) -> tuple[Match, ...]:
    if limit < 2 or any(m.tier == "name" for m in base.matches) or any(m.tier != "related" for m in head[:limit]):
        return head
    taken = {m.uri for m in head}
    best = next((m for m in head[limit:] if m.tier != "related"), None) or next(
        (m for m in base.matches if m.tier == "text" and m.uri not in taken), None
    )
    if best is None:
        return head
    rest = [m for m in head if m.uri != best.uri]
    return (*rest[: limit - 1], best, *rest[limit - 1 :])


def partial_first(partial: Sequence[Match], head: Sequence[Match]) -> tuple[Match, ...]:
    from a2kay.services.search import fuzzy  # noqa: PLC0415

    taken = {m.uri for m in partial}
    return (*partial, *(m for m in head if m.uri not in taken))[: max(fuzzy.SETTINGS.rerank_depth, len(head))]


def fills(base: Ranked, found: Tiers) -> bool:
    from a2kay.services.search import fuzzy  # noqa: PLC0415

    return not found.exact_only and (not base.matches or (fuzzy.SETTINGS.fill and not found.lookup))


def _resume(after: tuple[object, str]) -> tuple[int, float, str, str]:
    value, uri = after
    msg = "malformed cursor"
    try:
        tier, score, label, _, *_ = cast("list[object]", value)
    except (TypeError, ValueError) as exc:
        raise InvalidArgumentError(msg, details={"argument": "cursor"}) from exc
    if not isinstance(tier, int) or not isinstance(score, int | float) or not isinstance(label, str):
        raise InvalidArgumentError(msg, details={"argument": "cursor"})
    return tier, float(score), label, uri


def filled(after: tuple[object, str]) -> bool:
    _resume(after)
    return bool(cast("list[object]", after[0])[3])


def carried_head(after: tuple[object, str] | None) -> list[str] | str | None:
    if after is None:
        return None
    value = cast("list[object]", after[0])
    head = value[4] if len(value) > 4 else None
    if isinstance(head, str):
        return head
    if not isinstance(head, list) or not all(isinstance(r, str) for r in cast("list[object]", head)):
        msg = "malformed cursor"
        raise InvalidArgumentError(msg, details={"argument": "cursor"})
    return cast("list[str]", head)
