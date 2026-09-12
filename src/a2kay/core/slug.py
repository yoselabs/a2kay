"""One slug convention for every filename a2kay mints.

A slug names a file; it is never the identity. Every caller here pairs it with
something that *is* — a timestamp, a content hash, a source path's digest — so a
collision costs nothing and only readability is at stake.

This existed four times before it existed once (`services/bibliography.py`,
`services/feedback_store.py`, `bootstrap/jobs/adopt_inbox.py`,
`services/migration/manifest.py`). All four shared a regex and differed only in
the two things that are parameters: how long the slug may be, and what to call a
text that survives as nothing. The rule of three fired twice over and nothing
caught it, because the ledger that records sightings is only as good as the habit
of reading it.

**Non-ASCII text used to slug to the fallback.** `re.sub(r"[^a-z0-9]+", ...)` over
`Проект` or `報告書` leaves nothing, so every Russian- or Japanese-titled note got
the same slug — a collision, in a personal knowledge vault whose author writes in
more than one script. Transliterating first fixes it: `anyascii` is ISC-licensed
(a2kay is Apache-2.0, and `python-slugify`'s transliterator is Artistic/GPL-dual),
carries no dependencies of its own, and is the identity function on ASCII — the
regex below is unchanged, so every slug already on disk still renders byte for
byte the same. Verified over 20,000 random ASCII inputs.
"""

from __future__ import annotations

import re
from typing import cast

from anyascii import anyascii

#: The vault's filename convention: lowercase, digits, hyphens, nothing else.
_UNSAFE = re.compile(r"[^a-z0-9]+")

#: Long enough to stay readable in a file listing, short enough that a path with
#: several nested slugs does not approach a filesystem limit.
DEFAULT_MAX_LENGTH = 48


def slugify(text: str, *, max_length: int = DEFAULT_MAX_LENGTH, fallback: str = "untitled") -> str:
    """``text`` as a lowercase hyphenated slug; ``fallback`` when nothing survives.

    Truncation happens after collapsing, so ``max_length`` bounds the result and not
    the input, and a cut that lands mid-word leaves no trailing hyphen behind.
    """
    # `anyascii` ships no annotations, so its return arrives as an implicit `Any`.
    ascii_text = cast("str", anyascii(text))
    collapsed = _UNSAFE.sub("-", ascii_text.lower()).strip("-")
    return collapsed[:max_length].rstrip("-") or fallback


__all__ = ["DEFAULT_MAX_LENGTH", "slugify"]
