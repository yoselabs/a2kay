"""The base every lean wire model shares: members left out while unset, and the stub rule for a sensitive row."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer


def stubbed[T](data: T) -> T:
    """A sensitive entity's row with no title is a stub: ``title`` left out, not ``null``."""
    if isinstance(data, dict) and data.get("sensitivity") is not None and data.get("title") is None:
        data.pop("title", None)
    return data


def drop_none[T](data: T, keys: tuple[str, ...]) -> T:
    """``data`` without those of ``keys`` whose value is ``None``: absent, not ``null``, on the wire."""
    if isinstance(data, dict):
        for key in keys:
            if data.get(key) is None:
                data.pop(key, None)
    return data


#: A sensitive level as the wire shows it (entity-sensitivity). Normal is absence: the
#: member is left out, never ``null`` or ``"normal"``.
Sensitivity = Literal["private", "restricted"]


class Lean(BaseModel):
    """A wire model that leaves out its optional members while they are unset.

    ``_OMIT`` names the members that are absent rather than ``null`` on the wire. A
    member whose ``null`` means something (a waiting link's ``ref``) is not listed.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ()

    # A subclass in another module names ``BaseModel`` beside ``Lean`` (``class X(Lean, BaseModel)``): ruff
    # knows a pydantic model only by a direct ``BaseModel`` base, and without it reads every list default as
    # a mutable class attribute and every field annotation as a typing-only import.

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return drop_none(handler(self), self._OMIT)


def kind_and_id(data: object) -> object:
    """``data`` with the ``type`` and ``id`` its ``ref`` says, where the wire left them out (a2kay-rded)."""
    if isinstance(data, dict) and isinstance(ref := data.get("ref"), str) and "/" in ref:
        type_, id_ = ref.split("/", 1)
        return {**data, "type": data.get("type") or type_, "id": data.get("id") or id_}
    return data
