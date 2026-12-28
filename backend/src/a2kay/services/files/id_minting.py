"""The id a create with none supplied takes, by what the kind's ``id.type`` says an id is."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.files.file_pattern import PatternError
from a2kay.core.ids import dated_id
from a2kay.core.typed_errors import (
    IdRequiredError,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.files.placement import EntityPlacement


def minted_id(
    placement: EntityPlacement, schema: EntityType, title: str | None, fields: Mapping[str, object], parent: EntityURI | None = None
) -> str:
    """The id a create with none supplied takes, by what the kind's ``id.type`` says an id is.

    ``number``: the next one of the kind. ``slug``: the title's words, unique among the
    kind. ``date`` and ``instant``: the day (or moment) the kind's ``time`` field holds, as
    the name spells it. ``given``: the caller's, so none is an error. Inside the write
    scope, so no reservation is needed.
    """
    type_ = schema.name
    match schema.id.type:
        case "number":
            return free_number(placement, schema, title, fields, parent)
        case "slug" if title is not None and title.strip():  # a blank title names nothing
            return placement.mint_slug(type_, title)
        case "date" | "instant":
            if (stamped := dated_id(schema, fields)) is not None:
                return stamped
    msg = f"id_required: a {type_} is named by its id; pass an id" + (" or a title" if schema.id.type == "slug" else "")
    raise IdRequiredError(msg, details={"type": type_})


def free_number(
    placement: EntityPlacement, schema: EntityType, title: str | None, fields: Mapping[str, object], parent: EntityURI | None
) -> str:
    """The next number of the kind that no file already holds.

    The graph's highest number + 1 is blind to a file the graph does not hold under this kind, such as a
    legacy file in the kind's folder that declares another kind (``Tasks/0001-x.md`` typed ``list_item`` is
    ``list_item/1``). Handing out its number made every create refuse with ``id_exists`` for good, so the
    mint steps past each number whose file is on disk, under any name.
    """
    number = int(placement.mint_id(schema.name))
    while True:
        args = placement.build_args(schema, id_=str(number), title=title, parent=parent, fields=fields)
        try:
            taken = placement.path_for(schema, args).exists()
        except PatternError:  # a path the create refuses later, with its own reason
            taken = False
        if not (taken or placement.id_on_disk(schema, args)):
            return str(number)
        number += 1
