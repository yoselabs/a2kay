"""``find``: a row, its passages and neighbours, the facets, and the page that carries them."""

from __future__ import annotations

from typing import ClassVar, Literal, override

from page_tsv import Page
from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from a2kay.wire.models.lean import Lean, Sensitivity, drop_none, kind_and_id, stubbed
from a2kay.wire.models.search import SearchMatch


class RefTitle(Lean, BaseModel):
    """An entity named by its ``type/id`` ref and its title; ``children`` when it holds any.

    ``sensitivity`` is set when the entity is private or restricted; a withheld one is a stub,
    its ``title`` left out (entity-sensitivity D9)."""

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
    attachment's text, ``attachment`` names it, read with ``attachment(format="text")``."""

    _OMIT: ClassVar[tuple[str, ...]] = ("section", "attachment")

    section: str | None = None
    text: str
    attachment: str | None = None


class Neighbour(Lean, BaseModel):
    """An entity linked to a row, the edge that links them (a field, ``mention``,
    ``contained_in``) and which way it points: ``out`` from the row (the row is
    ``contained_in`` it), ``in`` to the row (it is ``contained_in`` the row)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("title",)

    ref: str = Field(min_length=1)
    title: str | None = None
    #: The kind of ``ref``; never on the wire, where the ref says it.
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
    #: The kind and id of ``ref``, taken from it when not given. The wire leaves them to it, but for
    #: ``type`` on a compact row of a text query: a non-empty ``type`` given is a ``type`` sent.
    type: str = ""
    id: str = ""
    #: The number people use for it under its parent, formatted (``ADR 0007``), when its kind keeps one.
    handle: str | None = None
    title: str | None = None
    #: Set when the row is private or restricted — shown only to a call that opted in.
    sensitivity: Sensitivity | None = None
    #: A private match the call was not shown: this row names it (``ref``, ``title``) so it can be linked, and carries nothing else.
    withheld: bool | None = None
    when: str | None = None
    when_source: str | None = None
    derived_from: str | None = None
    summary: str | None = None
    # How many entities it directly contains, when it contains any.
    children: int | None = None
    match: SearchMatch | None = None
    #: A ``related`` row the reranker rated under the floor: kept, never dropped (a2kay-ba8o.61).
    weak: bool | None = None
    #: The alias a ``name`` row was found by (``P168`` finds ``research/166``); absent when
    #: its ref, id or title was.
    alias: str | None = None
    hits: int | None = None
    #: The words of the text a ``partial`` row does not hold (it holds most of the others).
    missing: list[str] | None = None
    passages: list[Passage] | None = None
    related: list[Neighbour] | None = None
    #: The values of the columns ``find(fields=[…])`` asked for; a field the entity holds
    #: nothing for is left out. One value is a string, several are a list.
    fields: dict[str, str | list[str]] | None = None
    #: The title of each entity a link column of ``fields`` names, by its ref: saves the caller a read per name. A ref
    #: the call may not see, or one that waits for its entity, has none.
    titles: dict[str, str] | None = None
    #: The entity's ``status``, on a compact row only; a full row asks for it as a column.
    status: str | None = None
    #: Whether the wire carries ``type``: set by a ``type`` given. Never itself on the wire.
    with_type: bool = Field(default=False, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def _from_ref(cls, data: object) -> object:
        """``type`` and ``id`` come from the ref; a non-empty ``type`` given (a compact text row, or one read back) stays sent."""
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
    single-valued field then add up to less than ``total``."""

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
    """A ``find`` page: the rows, the cursor, how many match in all, and the counts by field.

    ``total`` counts the entities that match (with ``text``: the ``name`` and ``text`` rows).
    ``related`` counts the ``related`` rows this page carries after them: similar entities
    from a capped pool, never a population, so never part of ``total``. ``withheld`` counts
    the private matches left out because the call did not opt in; restricted ones are never
    counted (entity-sensitivity D7). ``undeclared`` names, per ``where`` field, the kinds in
    scope with entities that do not declare it, so none of theirs could match. ``filter``,
    on a page that matched nothing (``total`` 0), says how each argument was read. ``semantic``,
    on a text page, says the meaning leg is ``off`` (no chunk embedded yet) or ``partial`` (some
    not yet): the ranking is then mostly keywords. It is absent once every chunk is embedded.
    ``rerank: warming`` says the related rows keep the fused order because serve is still loading the
    rerank models (a2kay-6x01.43); it is absent once they are loaded. ``rerank: off`` says no reranker ran, so no related row
    was checked against the floor. ``weak`` counts the related rows the reranker rated under it; each is kept
    and marked ``weak: true`` (a2kay-ba8o.61)."""

    total: int = 0
    related: int | None = None
    #: How many ``related`` rows carry ``weak: true``.
    weak: int | None = None
    counts: list[Facets] | None = None
    withheld: int | None = None
    undeclared: dict[str, list[str]] | None = None
    filter: dict[str, object] | None = None
    semantic: Literal["off", "partial"] | None = None
    rerank: Literal["warming", "off"] | None = None
    #: ``withheld`` split by kind, so an agent can tell an absent name from one the call may not see.
    withheld_kinds: dict[str, int] | None = None
    #: A one-word text that matches nothing says so here, and lists no rows only close in meaning (a2kay-ba8o.7).
    note: str | None = None
    #: The closest titles and aliases to that word, best first, when any is close enough.
    did_you_mean: list[NameGuess] | None = None
    #: A several-word text that matches nothing: per word, how many items hold it (0: the vault does not know it).
    words: dict[str, int] | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        absent = ("next_cursor", "related", "weak", "counts", "withheld", "undeclared", "filter", "semantic", "rerank")
        return drop_none(handler(self), (*absent, "withheld_kinds", "note", "did_you_mean", "words"))
