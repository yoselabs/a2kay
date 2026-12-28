from __future__ import annotations

from typing import ClassVar, Literal, override

from page_tsv import Page
from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from a2kay.wire.models.lean import Lean, Sensitivity, drop_none, kind_and_id, stubbed
from a2kay.wire.models.search import SearchMatch


class RefTitle(Lean, BaseModel):
    """An entity named by its ``type/id`` ref and its title; ``children`` when it holds any.

    ``sensitivity`` is set when the entity is private or restricted; a withheld one is a stub,
    its ``title`` left out (entity-sensitivity D9).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("children", "sensitivity")

    ref: str = Field(min_length=1)
    title: str | None = None
    children: int | None = None
    sensitivity: Sensitivity | None = None

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return stubbed(drop_none(handler(self), self._OMIT))


class Passage(Lean, BaseModel):
    """Where a text query matched inside an entity: the section ``read(ref, section)``
    opens, and the words around the match. No section for a frontmatter statement; in an
    attachment's text, ``attachment`` names it, read with ``attachment(format="text")``.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("section", "attachment")

    section: str | None = None
    text: str
    attachment: str | None = None


class Neighbour(Lean, BaseModel):
    """An entity linked to a row, the edge that links them (a field, ``mention``,
    ``contained_in``) and which way it points: ``out`` from the row (the row is
    ``contained_in`` it), ``in`` to the row (it is ``contained_in`` the row).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("title",)

    ref: str = Field(min_length=1)
    title: str | None = None
    type: str
    edge: str = Field(min_length=1)
    dir: Literal["in", "out"]

    @model_validator(mode="before")
    @classmethod
    def _from_ref(cls, data: object) -> object:
        return kind_and_id(data)

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        data = drop_none(handler(self), self._OMIT)
        if isinstance(data, dict):
            data.pop("type", None)
        return data


class EntityRow(Lean, BaseModel):
    """One entity as ``find`` lists it: who it is, when it happened, and how it matched.

    ``when`` is its domain time at its precision, with ``when_source`` ``created`` when the kind
    declares a time field and the entity's was empty; a kind with none has ``created`` for its time,
    which says nothing more. ``summary`` is the kind's declared one-line summary, without the fields
    held at their default. ``match``, ``hits``, ``passages`` (at most two, each with the section ``read``
    opens) and ``related`` (at most three other hits of the query it links to; a neighbour the query did
    not find is in the ``read``) are set when the query had ``text``; ``alias`` on a ``name`` row an alias
    found. ``derived_from`` is the ref of the entity that holds an inline item.

    ``type`` and ``id`` are in the ``ref``: a row never sends ``id``, and one read back (a job over the
    spoke) takes both from it. A ``compact`` row (``find(rows="compact")``, a2kay-6x01.5) is ``ref``,
    ``title`` and ``status`` alone, with ``fields`` when columns were asked for and ``sensitivity`` on a
    stub. On a text query it also keeps ``type``, ``match`` and ``missing``, so a name row is told from a
    related one (a2kay-6x01.32).
    """

    _OMIT: ClassVar[tuple[str, ...]] = (
        "title",
        "status",
        "when",
        "when_source",
        "derived_from",
        "summary",
        "children",
        "match",
        "alias",
        "hits",
        "missing",
        "weak",
        "passages",
        "related",
        "sensitivity",
        "withheld",
        "fields",
        "titles",
        "handle",
    )

    ref: str = Field(min_length=1)
    type: str = ""
    id: str = ""
    handle: str | None = None
    title: str | None = None
    sensitivity: Sensitivity | None = None
    withheld: bool | None = None
    when: str | None = None
    when_source: str | None = None
    derived_from: str | None = None
    summary: str | None = None
    children: int | None = None
    match: SearchMatch | None = None
    weak: bool | None = None
    alias: str | None = None
    hits: int | None = None
    missing: list[str] | None = None
    passages: list[Passage] | None = None
    related: list[Neighbour] | None = None
    fields: dict[str, str | list[str]] | None = None
    titles: dict[str, str] | None = None
    status: str | None = None
    with_type: bool = Field(default=False, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def _from_ref(cls, data: object) -> object:
        if isinstance(data, dict) and "with_type" not in data:
            return kind_and_id({**data, "with_type": bool(data.get("type"))})
        return kind_and_id(data)

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        data = drop_none(handler(self), self._OMIT)
        if isinstance(data, dict):
            data.pop("id", None)
            if not self.with_type:
                data.pop("type", None)
        return data


class FacetValue(BaseModel):
    """One value and how many matches hold it; ``title`` names a link value's entity."""

    value: str | None
    count: int
    title: str | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return drop_none(handler(self), ("title",))


class Facets(BaseModel):
    """Counts of the whole match set by one field (one of ``find(counts=[…])``).

    ``truncated`` is set when more values exist than ``values`` lists: the counts of a
    single-valued field then add up to less than ``total``.
    """

    field: str
    values: list[FacetValue] = []
    truncated: bool | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return drop_none(handler(self), ("truncated",))


class NameGuess(BaseModel):
    """A did-you-mean: an entity whose title or alias is close to a name that matched nothing."""

    ref: str = Field(min_length=1)
    name: str


class FindPage(Page[EntityRow]):
    total: int = 0
    related: int | None = None
    weak: int | None = None
    counts: list[Facets] | None = None
    withheld: int | None = None
    undeclared: dict[str, list[str]] | None = None
    filter: dict[str, object] | None = None
    semantic: Literal["off", "partial"] | None = None
    rerank: Literal["warming", "off"] | None = None
    withheld_kinds: dict[str, int] | None = None
    note: str | None = None
    did_you_mean: list[NameGuess] | None = None
    words: dict[str, int] | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        absent = ("next_cursor", "related", "weak", "counts", "withheld", "undeclared", "filter", "semantic", "rerank")
        return drop_none(handler(self), (*absent, "withheld_kinds", "note", "did_you_mean", "words"))
