"""Opaque keyset cursors for the paginated verbs.

A page is resumed from the LAST KEY it returned, never from a row count. An offset
cursor is only correct while nothing writes: a row inserted before the window
shifts every later row left, so the next page repeats an item and drops one off the
end. In a vault that Obsidian, a job, and the fs-watcher all write to, "nothing
writes between two pages" is not a thing a reader can assume.

The cursor is opaque on purpose, and that is contract-safe by the shelf's own
words: ``page_tsv.Page`` documents ``next_cursor`` as "an opaque agent-only string
— never parsed or interpreted; tools mint it, agents echo it back." Encoding keeps
an agent from reading a key out of one and inventing its own.

``decode`` answers a malformed cursor with a typed input error. Both verbs used to
do ``int(cursor)`` straight on caller text, so a non-numeric cursor raised a bare
``ValueError`` and reached the wire as ``kind="bug"`` — a 500 for a caller's typo.

The primitive-shelf ledger tracks this as ``offset-cursor`` (SHELVED, count 2).
"""

from __future__ import annotations

import base64
import binascii

from a2kay.core.typed_errors import ValidationError

# Version prefix. A cursor minted by an older build must be rejected rather than
# decoded as something it is not, so the shape is checked before the payload.
_PREFIX = "k1."


def encode(key: str) -> str:
    """Mint the cursor that resumes a page after ``key``."""
    return _PREFIX + base64.urlsafe_b64encode(key.encode("utf-8")).decode("ascii")


def decode(cursor: str | None) -> str | None:
    """The key a cursor resumes after, or ``None`` for the first page.

    Raises :class:`ValidationError` (``kind="input"``) on anything this module did
    not mint — including an old-style numeric offset, which must not be mistaken
    for a key.
    """
    if not cursor:
        return None
    if not cursor.startswith(_PREFIX):
        raise _bad(cursor)
    try:
        # `validate=True` so a stray character is an error rather than silently
        # dropped, which would decode a corrupted cursor into a plausible key.
        # `b64decode` with `altchars` is the urlsafe variant that accepts it.
        key = base64.b64decode(cursor[len(_PREFIX) :].encode("ascii"), altchars=b"-_", validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, UnicodeEncodeError, ValueError) as exc:
        raise _bad(cursor) from exc
    if not key:
        # An empty payload is well-formed base64 and not a key.
        raise _bad(cursor)
    return key


def _bad(cursor: str) -> ValidationError:
    msg = "malformed cursor"
    return ValidationError(
        msg,
        hint="pass back the `next_cursor` from the previous page verbatim, or omit it for the first page",
        details={"reason": "bad_cursor", "cursor": cursor[:64]},
    )


__all__ = ["decode", "encode"]
