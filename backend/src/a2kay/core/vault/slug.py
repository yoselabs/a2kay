"""One slug convention for every filename a2kay mints.

A slug names a file; it is never the identity. Every caller here pairs it with
something that *is* — a timestamp, a content hash, a source path's digest — so a
collision costs nothing and only readability is at stake.

This existed four times before it existed once (`a2kay_migrations/knowledge/bibliography.py`,
`services/audit/feedback_store.py`, `bundled_jobs/adopt_inbox.py`,
`services/migration/manifest.py`). All four shared a regex and differed only in
the two things that are parameters: how long the slug may be, and what to call a
text that survives as nothing. The rule of three fired twice over and nothing
caught it, because the ledger that records sightings is only as good as the habit
of reading it.

**Non-ASCII text used to slug to the fallback.** `re.sub(r"[^a-z0-9]+", ...)` over
`Проект` or `報告書` leaves nothing, so every Russian- or Japanese-titled note got
the same slug — a collision, in a personal knowledge vault whose author writes in
more than one script. Transliterating first fixes it, and is the
identity on ASCII, so every slug already on disk still renders byte for byte the
same. The slug itself is the shelf's ``any_file.slugify``; this module keeps the
import path a2kay's callers use.
"""

from __future__ import annotations

from any_file import DEFAULT_SLUG_LENGTH as DEFAULT_MAX_LENGTH
from any_file import slugify


def word_slugify(text: str, *, max_length: int = DEFAULT_MAX_LENGTH, fallback: str = "untitled") -> str:
    """``text`` as a slug of at most ``max_length``, cut at a word boundary: the last partial word is dropped.

    ``slugify`` cuts at a fixed length, mid-word 84% of the time on sentence titles (``…-cogni``). A slug that
    fits is what ``slugify`` gives; a longer one ends at the last whole word that fits. One word longer than the
    limit is cut hard, there being no boundary to cut at.
    """
    whole = slugify(text, max_length=len(text) * 8 + 1, fallback=fallback)  # no cut: transliteration may lengthen
    if len(whole) <= max_length:
        return whole
    if whole[max_length] == "-":  # the cut falls on a boundary already
        return whole[:max_length]
    cut = whole.rfind("-", 0, max_length)
    return whole[:cut] if cut > 0 else whole[:max_length]


__all__ = ["DEFAULT_MAX_LENGTH", "slugify", "word_slugify"]
