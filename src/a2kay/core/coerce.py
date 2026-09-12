"""Total reads of untyped frontmatter values — a malformed one is dropped, never raised.

Frontmatter is user-authored YAML, so any field can hold anything: a mapping where a
list belongs, a date where a string belongs, nothing at all. Every reader that consumes
it in a2kay walks the **whole vault**, which is what makes the policy matter: a value
one reader cannot use must produce a miss for that one field, never an exception that
takes the walk — and every other file in it — down with it.

The stake is not hypothetical. `int(raw.get("timeout_seconds") or 300)` was the one
coercer in the job manifest parser that could raise, and one job file with
`timeout_seconds: "5m"` made every job in the directory undiscoverable (`567297a`).

Deliberately *not* a general coercion library. `JobMeta._as_text_sequence` answers a
different question — a bare scalar there is a one-item sequence and empty strings
survive, because a job's `triggers: "note.created"` is one trigger. Folding the two
together would abstract the part that is trivial and fight the part that differs.

"Wrote nothing" is `lean_wire.is_empty`, the same predicate the shelf applies when a
model is written out. One notion of absence per value (AGENTS.md §2) has to hold on
both sides of the boundary or it is not one notion. The local spelling was
`value in (None, "")`, which is an equality against literals — and equality is exactly
what lean-wire's own docstring records going wrong elsewhere, where two copies of the
test agreed on one consumer's types and nothing compared them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from lean_wire import is_empty

if TYPE_CHECKING:
    from collections.abc import Sequence


def opt_str(value: object) -> str | None:
    """``value`` as text, or ``None`` when the author wrote nothing. Never raises.

    ``0`` and ``False`` are NOT nothing: they are present values that happen to be
    falsy, and reading them as absent is the bug this module exists to avoid.
    """
    if is_empty(value):
        return None
    try:
        return str(value)
    except Exception:  # noqa: BLE001 — a field whose __str__ explodes is a miss, not a crash
        return None


def str_seq(value: object) -> tuple[str, ...]:
    """A sequence field as a tuple of non-empty strings. Never raises.

    A non-sequence — including a bare string — reads as empty: a field declared as a
    list and written as a scalar is a mistake to surface elsewhere, not to guess at.
    Items the author left blank are dropped, so a trailing YAML `-` costs nothing.
    """
    if not isinstance(value, (list, tuple)):
        return ()
    items: Sequence[Any] = value
    return tuple(text for text in (opt_str(item) for item in items) if text is not None)


__all__ = ["opt_str", "str_seq"]
