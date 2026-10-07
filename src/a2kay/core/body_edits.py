"""Exact-text edits to an entity's body (update-edits-body).

The shape of Claude's own ``Edit`` tool: replace ``old_string`` with ``new_string``, refused when
``old_string`` is not in the body or, without ``replace_all``, is in it more than once. Text an
edit does not name is never touched, so an agent that saw only part of a body cannot delete the
rest by editing it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from collections.abc import Sequence

#: One edit: ``(old_string, new_string, replace_all)``.
Edit: TypeAlias = tuple[str, str, bool]


def apply_edits(body: str, edits: Sequence[Edit]) -> str:
    """``body`` with ``edits`` applied in order; all or none, since a refusal raises before any write."""
    if not edits:
        msg = "invalid_argument: edits is empty — send at least one {old_string, new_string}"
        raise InvalidArgumentError(msg, details={"argument": "edits"})
    for index, (old, new, replace_all) in enumerate(edits):
        if not old:
            msg = f"invalid_argument: edits[{index}].old_string is empty"
            raise InvalidArgumentError(msg, details={"argument": "edits", "index": index, "found": 0})
        found = body.count(old)
        if found == 0 or (found > 1 and not replace_all):
            why = "matches nothing" if found == 0 else f"matches {found} times — add context or set replace_all"
            msg = f"invalid_argument: edits[{index}].old_string {why}; read the body again and copy the text exactly"
            raise InvalidArgumentError(msg, details={"argument": "edits", "index": index, "found": found})
        body = body.replace(old, new)
    return body


__all__ = ["Edit", "apply_edits"]
