"""The entity writes' arguments, checked as they arrive off the wire (the first layer of a write).

Each function here takes what an agent sent and returns plain values, or refuses: nothing
here reads an entity, the graph or the disk. That is what puts these checks before the
version check of :meth:`~a2kay.routers.entity.EntityRouter.update`: a refusal that needs
no entity is about the call itself, so it holds whatever the entity is at now.

Absence is normalized here, once (AGENTS §2): everything below the verb takes a plain
``dict``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from lean_wire import is_empty

from a2kay.core.entity import SERVER_OWNED, Projection, projection_of
from a2kay.core.typed_errors import InvalidArgumentError, ServerOwnedKeyError
from a2kay.core.uri import canonical_id
from a2kay.core.version import split_partial
from a2kay.routers._entity_helpers import reject_double_escaped
from a2kay.wire.models import Attach, BodyEdit

if TYPE_CHECKING:
    from a2kay.core.body_edits import Edit
    from a2kay.core.schema import FieldSpec


@dataclass(frozen=True)
class CreateArgs:
    """A create's arguments, checked: the id as stored, and the fields as sent."""

    supplied_id: str | None
    fields: dict[str, Any]
    attach: Attach | None


@dataclass(frozen=True)
class BodyChange:
    """An update's body arguments, checked: its edits as tuples, and whether its version came
    from a read that did not show the whole body (update-edits-body)."""

    edits: list[Edit] | None
    part: bool


@dataclass(frozen=True)
class Patch:
    """An update's field arguments, checked: ``fields`` (the title among them), ``add`` and
    ``remove``, and a job's projection state."""

    fields: dict[str, Any]
    adding: dict[str, Any]
    removing: dict[str, Any]
    projection: Projection | None


def create_args(
    *, title: str, id_: str | None, fields: Mapping[str, Any] | None, body: str | None, attach: Attach | Mapping[str, Any] | None
) -> CreateArgs:
    """A create's arguments checked: a double-escaped body, a server-owned key or a ``title``
    in ``fields``, and a title over more than one line are refused."""
    reject_double_escaped(body)
    attached = attach_of(attach)
    supplied_id = None if is_empty(id_) or id_ is None else canonical_id(id_)
    given = fields_in(fields or {}, argument="fields")
    if "title" in given:
        msg = "invalid_argument: title is its own argument, not a field"
        raise InvalidArgumentError(msg, details={"argument": "fields", "value": ["title"]})
    refuse_line_break(title)
    return CreateArgs(supplied_id=supplied_id, fields=given, attach=attached)


def body_change(body: str | None, edits: Sequence[BodyEdit | Mapping[str, Any]] | None, version: str) -> BodyChange:
    """An update's body arguments checked: ``body`` and ``edits`` together, a double-escaped
    text, and a whole ``body`` sent with the version of a partial read are refused."""
    reject_double_escaped(body)
    if edits is not None and body is not None:
        msg = "invalid_argument: send edits or body, not both"
        raise InvalidArgumentError(msg, details={"argument": "edits"})
    changes = [(e.old_string, e.new_string, e.replace_all) for e in map(_edit_of, edits)] if edits is not None else None
    for _, new, _ in changes or ():
        reject_double_escaped(new)
    _, part = split_partial(version)
    if part and body is not None:
        msg = "invalid_argument: this version is from a read that did not show the whole body, so body would delete the rest"
        raise InvalidArgumentError(
            msg,
            hint="change the body with edits, or read with section='*' and send its version with body",
            details={"argument": "body", "reason": "partial_read"},
        )
    return BodyChange(edits=changes, part=part)


def patch_args(
    specs: Sequence[FieldSpec],
    *,
    title: str | None,
    fields: Mapping[str, Any] | None,
    add: Mapping[str, Any] | None,
    remove: Mapping[str, Any] | None,
    projection: Mapping[str, Any] | None,
) -> Patch:
    """An update's ``fields``, ``add`` and ``remove``, each refused for a server-owned key, and
    ``add``/``remove`` for naming anything but a set; ``title`` joins the fields, one line."""
    given = fields_in(fields or {}, argument="fields")
    adding = fields_in(add or {}, argument="add")
    removing = fields_in(remove or {}, argument="remove")
    refuse_members_outside_sets(specs, adding, argument="add")
    refuse_members_outside_sets(specs, removing, argument="remove")
    if title is not None:
        refuse_line_break(title)
        given["title"] = title
    return Patch(fields=given, adding=adding, removing=removing, projection=projection_in(projection) if projection is not None else None)


def fields_in(fields: Mapping[str, Any], *, argument: str) -> dict[str, Any]:
    """``fields`` as the store takes them; a server-owned key is refused, never dropped."""
    owned = sorted(SERVER_OWNED & set(fields))
    if owned:
        msg = f"server_owned_key: {owned} are written by the server, never as fields"
        raise ServerOwnedKeyError(msg, hint=f"leave {', '.join(owned)} out of `{argument}`", details={"keys": owned})
    return dict(fields)


def refuse_members_outside_sets(specs: Sequence[FieldSpec], doc: Mapping[str, Any], *, argument: str, path: str = "") -> None:
    """Refuse ``add``/``remove`` naming a field that is not a set, or a set's members not as a list."""
    for name, value in doc.items():
        spec = next((s for s in specs if s.name == name), None)
        where = f"{path}{name}"
        if spec is not None and spec.is_set and isinstance(value, list):
            continue
        if spec is not None and spec.type == "object" and spec.fields and isinstance(value, Mapping):
            refuse_members_outside_sets(spec.fields, cast("Mapping[str, Any]", value), argument=argument, path=f"{where}.")
            continue
        if spec is not None and spec.is_set:
            msg = f"invalid_argument: `{argument}` takes {where}'s members as a list"
            raise InvalidArgumentError(msg, hint=f'{argument}={{"{name}": [<member>, …]}}', details={"argument": argument, "field": where})
        msg = f"invalid_argument: {where} is not a set, so `{argument}` cannot change it"
        raise InvalidArgumentError(
            msg, hint=f'set it with fields={{"{where}": <value>}}; null removes it', details={"argument": argument, "field": where}
        )


def refuse_line_break(title: str | None) -> None:
    """A title is one line: a raw newline broke one-line displays and frontmatter readers (r3 W8)."""
    if title is not None and ("\n" in title or "\r" in title):
        msg = "invalid_argument: a title is one line; put the rest in the body"
        raise InvalidArgumentError(msg, details={"argument": "title", "value": title})


def projection_in(raw: Mapping[str, Any]) -> Projection:
    """A job's projection state, as the store records it."""
    found = projection_of(raw.get("status"), raw)
    if found is None:
        msg = f"invalid_argument: projection status {raw.get('status')!r} is not pending, done or failed"
        raise InvalidArgumentError(msg, details={"argument": "projection", "allowed": ["pending", "done", "failed"]})
    return found


def attach_of(attach: Attach | Mapping[str, Any] | None) -> Attach | None:
    """``attach`` as the model: a job calling the verb in-process may hand the mapping the
    wire would have validated."""
    return Attach.model_validate(attach) if isinstance(attach, Mapping) else attach


def _edit_of(edit: BodyEdit | Mapping[str, Any]) -> BodyEdit:
    """``edit`` as the model: a job calling the verb in-process may hand the mapping the wire
    would have validated."""
    return BodyEdit.model_validate(edit) if isinstance(edit, Mapping) else edit


__all__ = [
    "BodyChange",
    "CreateArgs",
    "Patch",
    "attach_of",
    "body_change",
    "create_args",
    "fields_in",
    "patch_args",
    "projection_in",
    "refuse_line_break",
    "refuse_members_outside_sets",
]
