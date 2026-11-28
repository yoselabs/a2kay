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
import re
import zlib
from collections import OrderedDict
from typing import cast

from a2kay.core.typed_errors import CursorExpiredError, CursorMismatchError, InvalidArgumentError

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


#: A cursor the server holds (a2kay-6cwt.24): ``k4.`` and ten hex characters of the position it stands for. A page of a find
#: carries 13 bytes where the deflated position took 145-220 (its last row's title and uri, both long and unique), and a batch of
#: questions carries one a question. The cost: a cursor does not outlive the server or its last :data:`HELD` pages, and says so
#: (``cursor_expired``) instead of resuming anywhere else. The owner (2026-11-11): a cursor need not survive a restart.
_HELD_PREFIX = "k4."
_HELD_TOKEN = re.compile(r"[0-9a-f]{10}")
#: How many positions a server keeps: the last pages of every session, a few hundred bytes each.
HELD = 2000


class HeldCursors:
    """The positions of the pages a server has returned, by the short token a cursor carries.

    A position is ``(sort value, uri, fingerprint of the query)``: what :func:`encode_bound` put in the cursor itself. The token
    is derived from it, so a page asked twice is one entry; the oldest entry goes when more than ``keep`` are held."""

    def __init__(self, *, keep: int = HELD) -> None:
        self._keep = keep
        self._held: OrderedDict[str, tuple[object, str, str]] = OrderedDict()

    def mint(self, value: object, uri: str, query_fingerprint: str) -> str:
        """The cursor resuming after the row ``(value, uri)`` of the query fingerprinted."""
        # The value as JSON gives it back, as a deflated cursor did: a tuple is a list, a date is its text.
        kept = json.loads(json.dumps(value, default=str))
        token = hashlib.sha256(json.dumps([kept, uri, query_fingerprint], separators=(",", ":")).encode("utf-8")).hexdigest()[:10]
        self._held[token] = (kept, uri, query_fingerprint)
        self._held.move_to_end(token)
        while len(self._held) > self._keep:
            self._held.popitem(last=False)
        return _HELD_PREFIX + token

    def resolve(self, cursor: str | None, query_fingerprint: str) -> tuple[object, str] | None:
        """The ``(sort value, uri)`` a held cursor resumes after, or ``None`` for the first page.

        A cursor that is no token is ``invalid_argument``; one the server does not hold is ``cursor_expired``; one minted for another
        query is ``cursor_mismatch``."""
        if not cursor:
            return None
        token = cursor[len(_HELD_PREFIX) :]
        if not cursor.startswith(_HELD_PREFIX) or not _HELD_TOKEN.fullmatch(token):
            raise _bad(cursor)
        held = self._held.get(token)
        if held is None:
            msg = "cursor_expired: this server no longer holds that page's position"
            raise CursorExpiredError(msg, details={"argument": "cursor"})
        value, uri, minted_for = held
        if minted_for != query_fingerprint:
            msg = "cursor was minted for another query"
            raise CursorMismatchError(
                msg,
                hint="a cursor resumes only the query that returned it; start from the first page (omit `cursor`)",
            )
        self._held.move_to_end(token)
        return value, uri


def _bad(cursor: str) -> InvalidArgumentError:
    msg = "malformed cursor"
    return InvalidArgumentError(
        msg,
        hint="pass back the cursor a previous page returned, verbatim, or omit `cursor` for the first page",
        details={"argument": "cursor", "value": cursor[:64]},
    )


__all__ = ["HELD", "HeldCursors", "decode", "decode_bound", "encode", "encode_bound", "fingerprint"]
