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
import hashlib
import json
import zlib
from typing import cast

from a2kay.core.typed_errors import CursorMismatchError, InvalidArgumentError

# Version prefix. A cursor minted by an older build must be rejected rather than
# decoded as something it is not, so the shape is checked before the payload.
_PREFIX = "k1."


def encode(key: str) -> str:
    """Mint the cursor that resumes a page after ``key``."""
    return _PREFIX + base64.urlsafe_b64encode(key.encode("utf-8")).decode("ascii")


def decode(cursor: str | None) -> str | None:
    """The key a cursor resumes after, or ``None`` for the first page.

    Raises ``invalid_argument`` (``argument="cursor"``) on anything this module did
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


#: A cursor bound to the query that minted it (02-time-and-order §5.2): it carries the
#: last row's sort value and uri, and a fingerprint of the query, so replaying it against
#: another filter or order is refused instead of silently resuming somewhere arbitrary.
#: Not signed: it only carries a position, and every page re-applies the request's filters.
#: The payload is raw-deflated before it is encoded: a question's cursor carries its ranked
#: head (up to 30 refs, mostly of one or two kinds), and an agent pays for the cursor on every
#: page (a2kay-6x01.5: 1.1 KB as plain base64).
_BOUND_PREFIX = "k3."
#: Raw deflate: no zlib header or checksum, which cost 6 bytes a cursor and guard nothing here
#: (a corrupted cursor fails to inflate or to parse, either way a malformed cursor).
_RAW = -zlib.MAX_WBITS


def fingerprint(query: object) -> str:
    """8 hex of sha256 over ``query`` as canonical JSON — what a bound cursor must match."""
    canonical = json.dumps(query, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:8]


def encode_bound(value: object, uri: str, query_fingerprint: str) -> str:
    """Mint the cursor resuming after the row ``(value, uri)`` of the query fingerprinted."""
    payload = json.dumps({"v": value, "u": uri, "f": query_fingerprint}, separators=(",", ":"), default=str)
    deflate = zlib.compressobj(9, zlib.DEFLATED, _RAW)
    packed = deflate.compress(payload.encode("utf-8")) + deflate.flush()
    # The padding carries nothing: the decoder restores it.
    return _BOUND_PREFIX + base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")


def decode_bound(cursor: str | None, query_fingerprint: str) -> tuple[object, str] | None:
    """The ``(sort value, uri)`` a bound cursor resumes after, or ``None`` for the first page.

    A cursor from another build (an older prefix) or another query is refused, loud: the first
    is ``invalid_argument``, the second ``cursor_mismatch``. The value comes back as JSON gave
    it; the caller, which knows the sort field's type, restores it.
    """
    if not cursor:
        return None
    if not cursor.startswith(_BOUND_PREFIX):
        raise _bad(cursor)
    try:
        body = cursor[len(_BOUND_PREFIX) :]
        packed = base64.b64decode((body + "=" * (-len(body) % 4)).encode("ascii"), altchars=b"-_", validate=True)
        raw = zlib.decompress(packed, _RAW).decode("utf-8")
        payload = cast("dict[str, object]", json.loads(raw))
        value, uri, minted_for = payload["v"], str(payload["u"]), str(payload["f"])
    except (binascii.Error, zlib.error, UnicodeError, ValueError, TypeError, KeyError) as exc:
        raise _bad(cursor) from exc
    if minted_for != query_fingerprint:
        msg = "cursor was minted for another query"
        raise CursorMismatchError(
            msg,
            hint="a cursor resumes only the query that returned it; start from the first page (omit `cursor`)",
        )
    return value, uri


def _bad(cursor: str) -> InvalidArgumentError:
    msg = "malformed cursor"
    return InvalidArgumentError(
        msg,
        hint="pass back the cursor a previous page returned, verbatim, or omit `cursor` for the first page",
        details={"argument": "cursor", "value": cursor[:64]},
    )


__all__ = ["decode", "decode_bound", "encode", "encode_bound", "fingerprint"]
