"""Hints for the owner UI (ADR 0082): the unit of a field, the views of a kind, its queue."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from a2kay.core.schema.base import Spec


class FieldUi(Spec, BaseModel):
    """What the owner UI may be told about one field (ADR 0082): a unit the type cannot say. Never a look."""

    format: Literal["duration"] | None = None


class QueueSpec(Spec, BaseModel):
    """A kind's queue: the entities that wait for the owner (ADR 0082, amended by ADR 0086). Triage lists every declared queue.

    An item waits in one of two ways, and a queue says exactly one. ``status`` names the enum field whose ``classes``
    say what waits, ``waiting`` the class (``live``). Or ``empty`` names a field and the item waits while that field is
    empty (an ask while it has no ``answer``). ``owner`` is the field saying who owes it, ``due`` the datetime field
    saying when; both are optional. That is the whole grammar: one equality or one empty-test on one field.
    """

    status: str | None = None
    waiting: str | None = None
    empty: str | None = None
    owner: str | None = None
    due: str | None = None


class UiOptions(Spec, BaseModel):
    """The views a kind offers (ADR 0082): the enum a board groups by, which of its classes is the open one, how a list is
    ordered, whether it has a calendar."""

    board: str | None = None
    open: str | None = None
    sort: str | None = None
    calendar: bool | None = None


class UiHints(Spec, BaseModel):
    """Hints for the owner UI (ADR 0082): the UI decides how a kind looks and what it shows; these say what it cannot know.

    ``order`` puts fields first, ``together`` names fields shown as one block, ``hide`` fields that are noise on a page,
    ``options`` the views offered, ``queue`` makes the kind a source of Triage. The UI may ignore any of them.
    """

    order: tuple[str, ...] = ()
    together: tuple[tuple[str, ...], ...] = ()
    hide: tuple[str, ...] = ()
    options: UiOptions | None = None
    queue: QueueSpec | None = None
