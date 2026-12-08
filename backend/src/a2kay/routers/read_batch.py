"""A batch read, planned (ADR 0074): ``read(refs=[…])`` is several reads in one call.

Nothing here reads the vault: :func:`plan` turns what an agent sent into one
:class:`~a2kay.routers.entity_batch.Each` per ref, the arguments of one ordinary ``read`` (the call's own
values under the item's), or the refusal the item already earned. The router runs each as the single
call it is. A call-wide fault (no refs, too many, a ``ref`` beside them, a default no item takes)
refuses the whole call.

An item is a plain ref string, or an object: ``{"ref": …, "section": …}``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

from lean_wire import is_empty
from pydantic import BaseModel, ConfigDict, ValidationError

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers.entity_batch import Each, invalid
from a2kay.wire.models import Sensitive

#: The most refs one call takes: each is a whole read, up to 12 KB of body.
MAX_REFS = 20
#: The most the results of one call may total, as the client receives them. Once the refs read so far pass it,
#: the rest are not read: the reply stays a size a client can hold.
REPLY_BYTES = 200_000


#: What an item takes, said where a nested `options` is refused (ADR 0074: flat, beside the ref).
ITEM_KEYS_HINT = "an item is flat: {ref, section, aspect, outline, sensitive}, not {ref, options: {...}}"
#: What to do instead of a `fields` on a read, which has none (only `find` does; a2kay-ba8o.51).
TRIM_ADVICE = (
    "; read has no `fields`: trim with outline=true (outline, no body), section=<id> (one part) or aspect=<name> "
    "(a plugin's fields alone); to change part of a body, update takes `edits`"
)


class _ReadItem(BaseModel):
    """One ref as the wire sends it: a single ``read``'s arguments."""

    model_config = ConfigDict(extra="forbid")

    ref: str | None = None
    section: str | None = None
    aspect: str | None = None
    outline: bool = False
    sensitive: Sensitive | None = None


def plan(refs: Sequence[object], defaults: Mapping[str, object]) -> list[Each]:
    """Each ref's :class:`Each`: ``defaults`` (the call's values beside ``refs``) under the item's own."""
    if not refs or len(refs) > MAX_REFS:
        msg = f"invalid_argument: refs takes 1 to {MAX_REFS} entries; send fewer per call, and the rest in further calls"
        raise InvalidArgumentError(msg, details={"argument": "refs", "value": len(refs)})
    if "ref" in defaults:
        msg = "invalid_argument: ref beside refs: send one `ref`, or `refs` each with its own"
        raise InvalidArgumentError(msg, details={"argument": "ref"})
    try:
        _ReadItem.model_validate(defaults)
    except ValidationError as exc:
        refusal = invalid("", exc, _ReadItem, TRIM_ADVICE if "fields" in defaults else "")
        raise refusal from exc
    return [_each(i, raw, defaults) for i, raw in enumerate(refs)]


def _each(index: int, raw: object, shared: Mapping[str, object]) -> Each:
    item_: object = {"ref": raw} if isinstance(raw, str) else raw
    if not isinstance(item_, Mapping):
        return Each(index, refusal=InvalidArgumentError(f"invalid_argument: refs[{index}] is not a ref or an object"))
    try:
        item = _ReadItem.model_validate({**shared, **cast("Mapping[str, object]", item_)})
    except ValidationError as exc:
        refusal = invalid(f"refs[{index}]", exc, _ReadItem, TRIM_ADVICE if "fields" in item_ else "")
        if "options" in item_:
            refusal = InvalidArgumentError(str(refusal), hint=ITEM_KEYS_HINT, details=refusal.details)
        return Each(index, refusal=refusal)
    if item.ref is None or is_empty(item.ref):
        msg = f"invalid_argument: refs[{index}] has no ref"
        return Each(index, refusal=InvalidArgumentError(msg, details={"argument": f"refs[{index}].ref"}))
    return Each(index, args={name: getattr(item, name) for name in item.model_fields_set})


__all__ = ["ITEM_KEYS_HINT", "MAX_REFS", "REPLY_BYTES", "TRIM_ADVICE", "plan"]
