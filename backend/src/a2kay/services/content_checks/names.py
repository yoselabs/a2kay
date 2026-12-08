"""The names an entity answers to and how a link finds them: the vocabulary the content rules share."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, cast

from any_markdown import Markdown

from a2kay.core.link import Link
from a2kay.core.uri import canonical_id, resolution_key
from a2kay.services.excerpts import record_text_of

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.services.excerpts import RecordText

_WORD = re.compile(r"\w+")


class EntityNames:
    """A :class:`NameIndex` over entities already read: the doctor's, over the files it walked."""

    def __init__(
        self,
        entities: Sequence[Entity],
        schemas: Mapping[str, EntityType],
        folders: Mapping[str, Path] | None = None,
        vault: Path | None = None,
    ) -> None:
        self.vault = vault
        self._by_ref = {short_ref(e): e for e in entities}
        self._folders = folders or {}
        self._owner: dict[str, set[str]] = {}
        for entity in entities:
            for key in name_keys(entity, schemas.get(entity.type)):
                self._owner.setdefault(key.casefold(), set()).add(short_ref(entity))

    def entity(self, ref: str) -> Entity | None:
        return self._by_ref.get(ref)

    def holders(self, name: str) -> set[str]:
        return self._owner.get(resolution_key(name).casefold(), set())

    def first_name_holders(self, first_name: str) -> dict[str, str]:
        key = resolution_key(first_name).casefold() + " "
        return {
            ref: entity.title or ref
            for ref, entity in self._by_ref.items()
            if entity.type == "person" and any(n.casefold().startswith(key) for n in names_of(entity, None))
        }

    def record_text(self, ref: str) -> RecordText | None:
        """The text of a walked record's transcript or written projection; ``folders`` maps a ref to its attachments folder."""
        entity, folder = self._by_ref.get(ref), self._folders.get(ref)
        if entity is None or entity.meta is None or folder is None:
            return None
        return record_text_of(entity.type, entity.meta.attachments, folder)


def normalized_title(title: str | None) -> str:
    """The title two entities are compared by: case-folded, whitespace collapsed."""
    return " ".join((title or "").split()).casefold()


def short_ref(entity: Entity) -> str:
    """The qualified ref, canonical — how a finding and a link anchor name an entity."""
    return entity.ref.anchor


def words(text: str) -> set[str]:
    """The words of ``text``, case-folded; a number is its canonical form, so ``0007`` and ``7`` are one word."""
    return {canonical_id(word.casefold()) for word in cast("list[str]", _WORD.findall(text))}


#: Words that join a name to nothing: a label sharing only these with a target does not name it.
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
    ]
)


def _is_code(word: str) -> bool:
    """A model number or SKU (``GQ800A``): letters and digits together."""
    return len(word) >= 4 and any(c.isdigit() for c in word) and any(c.isalpha() for c in word)


def shares_a_name_word(label: str, names: Iterable[str]) -> bool:
    """Whether ``label`` has a word, other than a stopword, that is a word of one of ``names``, or a code written
    inside a longer code of theirs (``GQ800A`` in ``65GQ800A``: a part number carries its series and size)."""
    mine = words(label) - _STOPWORDS
    theirs = set().union(*(words(n) for n in names)) - _STOPWORDS
    return bool(mine & theirs) or any(_is_code(w) and any(w in t for t in theirs) for w in mine)


def aliases_of(entity: Entity) -> list[str]:
    aliases = entity.fields.get("aliases")
    return [str(a) for a in cast("list[object]", aliases)] if isinstance(aliases, list) else []


def names_of(entity: Entity, schema: EntityType | None) -> list[str]:
    """Every name an entity answers to as people write it: title, aliases, handle (``ADR 0007``)."""
    return [n for n in (entity.title, *aliases_of(entity), handle_label(entity, schema)) if n]


def name_keys(entity: Entity, schema: EntityType | None) -> set[str]:
    """Every key a link to the entity may be written with: its names, its id and its ``type/id``."""
    return {resolution_key(n) for n in (*names_of(entity, schema), entity.id, short_ref(entity))}


def handle_label(entity: Entity, schema: EntityType | None) -> str | None:
    """The handle an entity is numbered by under its parent as people write it (``ADR 0007``), else ``None``."""
    return schema.handle_label(entity.fields.get("handle")) if schema is not None else None


def anchored_links(entity: Entity, schema: EntityType | None) -> Iterable[tuple[str, str, str]]:
    """``(type/id, label, where)`` for every anchored link with a label: body, then link fields."""
    for link in Markdown(entity.body).wikilinks:
        if link.name and "/" in link.anchor:
            yield resolution_key(link.anchor), link.name, "body"
    for spec in schema.fields if schema is not None else ():
        if spec.link_target is None:
            continue
        raw = entity.fields.get(spec.name)
        values = cast("list[object]", raw) if isinstance(raw, list) else [raw]
        for value in values:
            if isinstance(value, Link) and value.ref is not None and value.text:
                yield value.ref.anchor, value.text, spec.name


ANCHOR = re.compile(r"\[\[([^|\]]+)")


def link_anchors(raw: object) -> set[str]:
    """The ``type/id`` (or text, while it waits) each link of a field's value names, read or still stored."""
    values = cast("list[object]", raw) if isinstance(raw, list) else [raw]
    out: set[str] = set()
    for value in values:
        if isinstance(value, Link):
            out.add(value.anchor)
        elif isinstance(value, str) and value.strip():
            found = ANCHOR.match(value.strip())
            out.add(found[1].strip() if found else value.strip())
    return out
