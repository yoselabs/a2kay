"""``Entity`` — the unit a2kay reads, validates and writes, however it arrived.

a2kay's rows are markdown files, but the file is only one way to obtain one:
``entity.create`` takes a frontmatter+body payload straight off the MCP wire and
validates it before anything is written. Both paths converge here, so this is the unit —
not a file, not a payload, and not three loose arguments.

**Two strata, and only one of them is typed.** ``type``, ``id``, ``uri``, ``path`` and
``version`` are strings a2kay constructs itself: a caller never supplies them raw, so no
user value reaches a validator through them. ``frontmatter`` stays an open mapping.

That asymmetry is the point, and it is why this is a model and not a schema. Reads must
be TOTAL. One job file carrying ``timeout_seconds: "5m"`` once made every job in its
directory undiscoverable, because the read path raised on the one bad row and the caller
was listing a folder. A model that validated frontmatter would put that failure back.
Frontmatter is coerced where it is USED (``core/coerce.py``), never at the read edge.

``title`` is a property, not a field: the title is a frontmatter key, and a field would
be the same value stored twice with nothing keeping the copies equal.

**An entity keeps its author's comments.** Pydantic rebuilds the mapping it validates,
and a plain ``dict[str, Any]`` field therefore turns a ruamel ``CommentedMap`` into a bare
dict — every comment a human wrote in the file, gone, silently, on any round trip.
:data:`Frontmatter` is annotated with a pass-through validator so the map arrives intact.
That is what makes :meth:`Entity.to_document` safe to have at all, and it is what stops
the obvious ``frontmatter_io.write(path, e.to_document())`` from being a landmine.

The wire is the one place the comments stop, and correctly so: ``EntityRead.frontmatter``
is a plain ``dict[str, Any]``, so pydantic rebuilds the map on its way out to MCP.

There is deliberately no ``Entity.merged()``. Merging a patch into a document is the
entity store's job and it is not a copy — ``yaml_merge.merge_into`` merges into the base
map IN PLACE, so a "merged" method on a frozen model would either mutate its own receiver
or deep-copy a map it has no reason to copy. A write names the keys it changes
(``set`` / ``unset`` / ``body``) and the store applies them.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, PlainValidator

from a2kay.core.frontmatter_io import Document
from a2kay.core.uri import EntityURI, canonical_id

#: Frontmatter as parsed, handed through pydantic untouched.
#:
#: Arbitrary vault YAML — the ``dict[str, Any]`` looseness is the contract, same
#: justification as ``frontmatter_io.Document``. The :class:`~pydantic.PlainValidator` is
#: what keeps a ruamel ``CommentedMap`` a ``CommentedMap``: pydantic's own ``dict``
#: validation rebuilds the mapping, which drops the comment attachments ruamel hangs off
#: it. Nothing else about the value is trusted or checked, which is the point — see the
#: module docstring on why reads have to stay total.
Frontmatter = Annotated[dict[str, Any], PlainValidator(lambda v: v)]


class Entity(BaseModel):
    """One entity, complete enough to validate and to hand back across a layer.

    Frozen, so a caller cannot edit what a store returned and expect the vault to
    agree. A write names what changes; it never mutates what it was given.
    """

    model_config = ConfigDict(frozen=True)

    type: str
    id: str = ""
    # Absent until written: a create validates before it has an address, and a
    # composed-but-unwritten entity has no location. `None`, not `""` — one notion
    # of absence per value (AGENTS.md §2), and `""` is a real (if useless) path.
    uri: str | None = None
    path: str | None = None  # vault-relative; RETURNED by a store, never supplied to one
    version: str | None = None
    frontmatter: Frontmatter = {}
    body: str = ""

    @property
    def title(self) -> str | None:
        """The entity's title, read from frontmatter — never a second copy of it."""
        value = self.frontmatter.get("title")
        return None if value is None else str(value)

    @property
    def ref(self) -> EntityURI:
        """This entity's ``(type, id)`` address, canonical per ADR 0032."""
        return EntityURI(type=self.type, id=canonical_id(self.id))

    @classmethod
    def from_document(cls, type_: str, doc: Document, **fields: Any) -> Entity:
        """The parsed file, plus the type the file itself could not tell you.

        Parsing markdown yields frontmatter and body; which TYPE they are is a question
        only the path and the schemas can answer, which is why ``Document`` does not
        carry one and this is a separate step.
        """
        return cls(type=type_, frontmatter=doc.frontmatter, body=doc.body, **fields)

    def to_document(self) -> Document:
        """This entity as the parse-shaped document the write side takes.

        Safe because :data:`Frontmatter` preserved the map: a document built from an
        entity that was read from a file still carries that file's comments.
        """
        return Document(frontmatter=self.frontmatter, body=self.body)


__all__ = ["Entity", "Frontmatter"]
