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

_PREFIX = "k1."


def encode(key: str) -> str:
    return _PREFIX + base64.urlsafe_b64encode(key.encode("utf-8")).decode("ascii")


def decode(cursor: str | None) -> str | None:
    if not cursor:
        return None
    if not cursor.startswith(_PREFIX):
        raise _bad(cursor)
    try:
        key = base64.b64decode(cursor[len(_PREFIX) :].encode("ascii"), altchars=b"-_", validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, UnicodeEncodeError, ValueError) as exc:
        raise _bad(cursor) from exc
    if not key:
        raise _bad(cursor)
    return key


_BOUND_PREFIX = "k3."
_RAW = -zlib.MAX_WBITS


def fingerprint(query: object) -> str:
    canonical = json.dumps(query, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:8]


def encode_bound(value: object, uri: str, query_fingerprint: str) -> str:
    payload = json.dumps({"v": value, "u": uri, "f": query_fingerprint}, separators=(",", ":"), default=str)
    deflate = zlib.compressobj(9, zlib.DEFLATED, _RAW)
    packed = deflate.compress(payload.encode("utf-8")) + deflate.flush()
    return _BOUND_PREFIX + base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")


def decode_bound(cursor: str | None, query_fingerprint: str) -> tuple[object, str] | None:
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


_HELD_PREFIX = "k4."
_HELD_TOKEN = re.compile(r"[0-9a-f]{10}")
HELD = 2000


class HeldCursors:
    def __init__(self, *, keep: int = HELD) -> None:
        self._keep = keep
        self._held: OrderedDict[str, tuple[object, str, str]] = OrderedDict()

    def mint(self, value: object, uri: str, query_fingerprint: str) -> str:
        kept = json.loads(json.dumps(value, default=str))
        token = hashlib.sha256(json.dumps([kept, uri, query_fingerprint], separators=(",", ":")).encode("utf-8")).hexdigest()[:10]
        self._held[token] = (kept, uri, query_fingerprint)
        self._held.move_to_end(token)
        while len(self._held) > self._keep:
            self._held.popitem(last=False)
        return _HELD_PREFIX + token

    def resolve(self, cursor: str | None, query_fingerprint: str) -> tuple[object, str] | None:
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
