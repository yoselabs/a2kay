"""Sensitivity levels and the visibility a read is made under (entity-sensitivity).

Three levels, ordered by who must attest before an agent sees the content:

- normal — the default, spelled by leaving the mark out (one notion of absence);
- ``private`` — "never unprompted": an agent may opt in, with a logged reason;
- ``restricted`` — medical, genetic, identity numbers: the owner approves each call.

A level is a rank in SQL (``0 < 1 < 2``) so every filter is ``level <= ceiling``.
:class:`Visibility` is what a read is made under. It has no default anywhere in the read
model (design D5): every caller chooses, and the type checker names the ones that did not.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, cast

if TYPE_CHECKING:
    from collections.abc import Generator

    from a2kay.core.typed_errors import A2KayError

#: A level as the vault spells it; normal is absence, never written.
Level = Literal["private", "restricted"]
LEVELS: tuple[Level, ...] = ("private", "restricted")
_RANK: dict[str, int] = {"private": 1, "restricted": 2}
NORMAL_RANK = 0
RESTRICTED_RANK = 2


def rank(level: str | None) -> int:
    """``level`` as a rank: ``None`` (normal) is 0; an unknown spelling counts as restricted.

    Unknown is the cautious reading: a value the meta-schema would refuse must never make
    an entity more visible than any level it might have meant.
    """
    if level is None or level == "":
        return NORMAL_RANK
    return _RANK.get(level, RESTRICTED_RANK)


#: Whether the call in progress is made under an enforcing vault (ADR 0077). A vault that does not enforce shows
#: no mark on any reply, so :func:`level_of` answers ``None`` for it; outside a call (the indexer) marks are kept.
_SHOWN: ContextVar[bool] = ContextVar("a2kay_sensitivity_shown", default=True)


@contextlib.contextmanager
def marks_shown(*, shown: bool) -> Generator[None]:
    """Show, or hide, the level marks :func:`level_of` gives, for the block (a call under a vault with sensitivity off hides them)."""
    token = _SHOWN.set(shown)
    try:
        yield
    finally:
        _SHOWN.reset(token)


def level_of(value: int | None) -> Level | None:
    """A rank back as the level the wire shows; ``None`` for normal, and for every rank when the vault does not enforce."""
    if value is None or value <= NORMAL_RANK or not _SHOWN.get():
        return None
    return "private" if value == 1 else "restricted"


def parse_level(value: object) -> Level | None:
    """A frontmatter or schema value as a level; anything else is ``None`` (validation reports it)."""
    return cast("Level", value) if value in _RANK else None


@dataclass(frozen=True)
class Visibility:
    """The highest level a read may return. ``ceiling`` is a rank."""

    ceiling: int

    def admits(self, level: str | int | None) -> bool:
        """Whether content at ``level`` (a level, a rank, or ``None`` for normal) is visible."""
        value = level if isinstance(level, int) else rank(level)
        return value <= self.ceiling

    def raised(self, level: Level) -> Visibility:
        """This visibility with its ceiling at least ``level``."""
        return Visibility(max(self.ceiling, rank(level)))


NORMAL = Visibility(NORMAL_RANK)
PRIVATE = Visibility(1)
FULL = Visibility(RESTRICTED_RANK)


def require_visible(level: str | int | None, ref: str, visibility: Visibility, *, member: str = "ref") -> None:
    """Refuse, loudly, a call that named content above its ceiling (design D8):
    ``restricted`` or ``private_withheld``, each carrying only what was named (``details``:
    ``ref``, or ``field`` for a field declared sensitive) and the opt-in hint."""
    if visibility.admits(level):
        return
    from a2kay.core.typed_errors import PrivateWithheldError, RestrictedError  # noqa: PLC0415 — errors import nothing back

    value = level if isinstance(level, int) else rank(level)
    if value >= RESTRICTED_RANK:
        msg = f"restricted: {ref} needs the owner's approval"
        raise RestrictedError(msg, details={member: ref})
    msg = f"private_withheld: {ref} is private"
    raise PrivateWithheldError(msg, details={member: ref})


#: Consent outcomes, mildest first.
_CONSENT_ORDER = ("agent", "user", "declined")


@dataclass
class Exposure:
    """What one call carried and how it was let through (audit v3, design D12).

    Held by the call (:class:`a2kay.core.calls.call_context.Call`), filled by the verb, written by
    the audit emitter. ``consent`` is ``agent`` (a private opt-in), ``user`` (an approved
    elicitation) or ``declined``.
    """

    refs: dict[str, Level] = field(default_factory=dict)
    consent: str | None = None
    #: How many times the owner was asked in this call, and the refusal (``consent_declined`` or
    #: ``consent_unavailable``) that ended the asking: the rest of the call is refused with it, unasked.
    asked: int = 0
    refused: type[A2KayError] | None = None

    def agreed(self, outcome: str) -> None:
        """Record how a request was let through; the worst of the call's outcomes stays (declined over
        user over agent), so a later approval does not hide an earlier refusal."""
        held = _CONSENT_ORDER.index(self.consent) if self.consent in _CONSENT_ORDER else -1
        if _CONSENT_ORDER.index(outcome) >= held:
            self.consent = outcome

    def saw(self, ref: str, level: str | None) -> None:
        """Note that the response carried ``ref`` at ``level``; the highest level noted wins."""
        found = parse_level(level)
        if found is not None and rank(found) >= rank(self.refs.get(ref)):
            self.refs[ref] = found

    def lines(self) -> list[dict[str, str]] | None:
        return [{"ref": ref, "level": level} for ref, level in self.refs.items()] or None


__all__ = [
    "FULL",
    "LEVELS",
    "NORMAL",
    "NORMAL_RANK",
    "PRIVATE",
    "RESTRICTED_RANK",
    "Exposure",
    "Level",
    "Visibility",
    "level_of",
    "marks_shown",
    "parse_level",
    "rank",
    "require_visible",
]
