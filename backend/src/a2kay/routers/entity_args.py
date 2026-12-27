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
from typing import TYPE_CHECKING, cast

from lean_wire import is_empty
from pydantic import BaseModel, ValidationError

from a2kay.core.calls.transcript import text_of
from a2kay.core.entity import SERVER_OWNED
from a2kay.core.typed_errors import InvalidArgumentError, ServerOwnedKeyError
from a2kay.core.uri import canonical_id
from a2kay.core.version import split_partial
from a2kay.core.writes.field_patch import member_label, same_member
from a2kay.routers._entity_helpers import reject_double_escaped
from a2kay.wire.models import Attach, BodyEdit, BodyFile

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.schema import FieldSpec
    from a2kay.core.writes.body_edits import Edit


@dataclass(frozen=True)
class CreateArgs:
    """A create's arguments, checked: the id as stored, and the fields as sent."""

    supplied_id: str | None
    fields: dict[str, object]
    attach: Attach | None
    body_file: BodyFile | None
    transcript: str | None


@dataclass(frozen=True)
class BodyChange:
    """An update's body arguments, checked: its edits as tuples, and whether its version came
    from a read that did not show the whole body (update-edits-body)."""

    edits: list[Edit] | None
    part: bool
    body_file: BodyFile | None


@dataclass(frozen=True)
class Patch:
    """An update's field arguments, checked: ``fields`` (the title among them), ``add`` and
    ``remove``."""

    fields: dict[str, object]
    adding: dict[str, object]
    removing: dict[str, object]


def split_title(title: str | None, fields: Mapping[str, object] | None) -> tuple[str | None, dict[str, object] | None]:
    """A create's title wherever it was sent, and ``fields`` without it: beside ``fields`` or inside, both
    spellings of one thing. Sent twice and different, it is refused; the call does not pick one."""
    if fields is None or "title" not in fields:
        return title, None if fields is None else dict(fields)
    inner = fields["title"]
    rest = {k: v for k, v in fields.items() if k != "title"}
    if title is not None and inner != title:
        msg = f"invalid_argument: title is given twice and differs ({title!r} beside fields, {inner!r} in fields); send it once"
        raise InvalidArgumentError(msg, details={"argument": "title", "value": [title, inner]})
    return (inner if isinstance(inner, str) else title), (rest if isinstance(inner, str) else dict(fields))


def create_args(
    *,
    title: str,
    id_: str | None,
    fields: Mapping[str, object] | None,
    body: str | None,
    attach: Attach | Mapping[str, object] | str | None,
    body_file: BodyFile | Mapping[str, object] | str | None = None,
    transcript: str | None = None,
) -> CreateArgs:
    """A create's arguments checked: a double-escaped body, a body sent both as text and as a file,
    a server-owned key or a ``title`` in ``fields``, and a title over more than one line are refused."""
    reject_double_escaped(body)
    attached = attach_of(attach)
    from_file = body_file_of(body_file)
    refuse_two_bodies(from_file, body=body)
    supplied_id = None if is_empty(id_) or id_ is None else canonical_id(id_)
    given = fields_in(fields or {}, argument="fields")
    if "title" in given:
        msg = "invalid_argument: title is its own argument, not a field"
        raise InvalidArgumentError(msg, details={"argument": "fields", "value": ["title"]})
    refuse_line_break(title)
    return CreateArgs(
        supplied_id=supplied_id, fields=given, attach=attached, body_file=from_file, transcript=text_of(transcript, argument="transcript")
    )


def body_change(
    body: str | None,
    edits: Sequence[BodyEdit | Mapping[str, object]] | None,
    version: str,
    body_file: BodyFile | Mapping[str, object] | str | None = None,
) -> BodyChange:
    """An update's body arguments checked: two of ``body``, ``edits`` and ``body_file`` together,
    a double-escaped text, and a whole body (``body`` or ``body_file``) sent with the version of a
    partial read are refused."""
    reject_double_escaped(body)
    from_file = body_file_of(body_file)
    refuse_two_bodies(from_file, body=body, edits=edits)
    if edits is not None and body is not None:
        msg = "invalid_argument: send edits or body, not both"
        raise InvalidArgumentError(msg, details={"argument": "edits"})
    changes = [(e.old_string, e.new_string, e.replace_all) for e in map(_edit_of, edits)] if edits is not None else None
    for _, new, _ in changes or ():
        reject_double_escaped(new)
    _, part = split_partial(version)
    if part and (body is not None or from_file is not None):
        argument = "body" if body is not None else "body_file"
        msg = (
            f"invalid_argument: this version ends in ~part: it comes from a read that showed only part of the body "
            f"(a document over about 12 KB reads as its lead and an outline), so {argument} would delete the rest"
        )
        raise InvalidArgumentError(
            msg,
            hint=f"change the text with edits (old_string/new_string), or read with section='*' and send that version with {argument}",
            details={"argument": argument, "reason": "partial_read"},
        )
    return BodyChange(edits=changes, part=part, body_file=from_file)


def refuse_two_bodies(body_file: BodyFile | None, *, body: str | None, edits: object = None) -> None:
    """A body comes one way: ``body_file`` with ``body`` or ``edits`` is refused."""
    if body_file is None:
        return
    other = "body" if body is not None else "edits" if edits is not None else None
    if other is not None:
        msg = f"invalid_argument: send body_file or {other}, not both"
        hint = f"leave out {other}: the body is the file's text"
        raise InvalidArgumentError(msg, hint=hint, details={"argument": "body_file", "with": other})


def patch_args(
    specs: Sequence[FieldSpec],
    *,
    title: str | None,
    fields: Mapping[str, object] | None,
    add: Mapping[str, object] | None,
    remove: Mapping[str, object] | None,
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
    return Patch(fields=given, adding=adding, removing=removing)


def replace_sets(
    specs: Sequence[FieldSpec], held: Mapping[str, object], patch: Patch, names: Sequence[str], kinds: Collection[str]
) -> Patch:
    """``patch`` with each set in ``names`` replaced whole: its members in ``fields`` become the set, by adding
    the new ones and removing the held ones the list leaves out (a2kay-wl94.7, ADR 0064). A name must be a
    top-level set and sit in ``fields``, a list; an empty list empties the set."""
    fields, adding, removing = dict(patch.fields), dict(patch.adding), dict(patch.removing)
    for name in names:
        spec = next((s for s in specs if s.name == name), None)
        if spec is None or not spec.is_set:
            msg = f"invalid_argument: replace names {name!r}, which is not a set field"
            hint = "replace takes the names of set fields; any other field is replaced by `fields` alone"
            raise InvalidArgumentError(msg, hint=hint, details={"argument": "replace", "field": name})
        sent = fields.pop(name, None)
        if not isinstance(sent, list):
            msg = f"invalid_argument: replace names {name!r}, so `fields` must hold its new members as a list"
            raise InvalidArgumentError(msg, hint=f'fields={{"{name}": [<member>, …]}}', details={"argument": "replace", "field": name})
        members = cast("list[object]", sent)
        stored = held.get(name)
        kept: list[object] = cast("list[object]", stored) if isinstance(stored, list) else []
        gone = [m for m in kept if not any(same_member(m, n, spec, kinds) for n in members)]
        if gone:
            removing[name] = [member_label(m, spec, kinds) if spec.link_target is not None else m for m in gone]
        if members:
            adding[name] = members
    return Patch(fields=fields, adding=adding, removing=removing)


def fields_in(fields: Mapping[str, object], *, argument: str) -> dict[str, object]:
    """``fields`` as the store takes them; a server-owned key is refused, never dropped."""
    owned = sorted(SERVER_OWNED & set(fields))
    if owned:
        msg = f"server_owned_key: {owned} are written by the server, never as fields"
        raise ServerOwnedKeyError(msg, hint=f"leave {', '.join(owned)} out of `{argument}`", details={"keys": owned})
    return dict(fields)


def refuse_members_outside_sets(specs: Sequence[FieldSpec], doc: Mapping[str, object], *, argument: str, path: str = "") -> None:
    """Refuse ``add``/``remove`` naming a field that is not a set, or a set's members not as a list."""
    for name, value in doc.items():
        spec = next((s for s in specs if s.name == name), None)
        where = f"{path}{name}"
        if spec is not None and spec.is_set and isinstance(value, list):
            continue
        if spec is not None and spec.type == "object" and spec.fields and isinstance(value, Mapping):
            refuse_members_outside_sets(spec.fields, cast("Mapping[str, object]", value), argument=argument, path=f"{where}.")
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


def attach_of(attach: Attach | Mapping[str, object] | str | None) -> Attach | None:
    """``attach`` as the model: a bare path is the file to store as it is, and a job calling the verb
    in-process may hand the mapping the wire would have validated. An empty path is none."""
    if isinstance(attach, str):
        return None if is_empty(attach) else Attach(local_file=attach)
    _refuse_sequence(attach, "attach", '{"local_file": "/path/a.pdf"}')
    return _validated(Attach, attach, "attach", '{"local_file": "/path/a.pdf"}') if isinstance(attach, Mapping) else attach


def _validated[M: BaseModel](model: type[M], value: Mapping[str, object], argument: str, example: str) -> M:
    """``value`` as ``model``; a mapping the model refuses (a missing or unknown key) is a typed refusal, not a traceback."""
    try:
        return model.model_validate(value)
    except ValidationError as exc:
        found = "; ".join(f"{'.'.join(map(str, e['loc'])) or argument}: {e['msg']}" for e in exc.errors())
        msg = f"invalid_argument: {argument} is not shaped as expected ({found})"
        raise InvalidArgumentError(msg, hint=f"send {argument} like {example}", details={"argument": argument}) from exc


def _refuse_sequence(value: object, argument: str, example: str) -> None:
    """A list where the argument is one object: the CLI sends no validated model, so a list got here."""
    if isinstance(value, (list, tuple)):
        msg = f"invalid_argument: {argument} is one object, not a list (one per call)"
        hint = f"send one {argument} like {example}; for several files use items, each with its own {argument}"
        raise InvalidArgumentError(msg, hint=hint, details={"argument": argument, "value": "list"})


def body_file_of(body_file: BodyFile | Mapping[str, object] | str | None) -> BodyFile | None:
    """``body_file`` as the model: a bare path is the file read whole, and a job calling the verb
    in-process may hand the mapping the wire would have validated. An empty path is none."""
    if isinstance(body_file, str):
        return None if is_empty(body_file) else BodyFile(local_file=body_file)
    _refuse_sequence(body_file, "body_file", '{"local_file": "/path/body.md"}')
    return _validated(BodyFile, body_file, "body_file", '{"local_file": "/path/body.md"}') if isinstance(body_file, Mapping) else body_file


def _edit_of(edit: BodyEdit | Mapping[str, object]) -> BodyEdit:
    """``edit`` as the model: a job calling the verb in-process may hand the mapping the wire
    would have validated."""
    return BodyEdit.model_validate(edit) if isinstance(edit, Mapping) else edit


__all__ = [
    "BodyChange",
    "CreateArgs",
    "Patch",
    "attach_of",
    "body_change",
    "body_file_of",
    "create_args",
    "fields_in",
    "patch_args",
    "refuse_line_break",
    "refuse_members_outside_sets",
    "refuse_two_bodies",
]
