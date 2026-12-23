"""Excerpt rules (ADR 0065): the passage of a cited record that an observation or a judgement rests on.

An entity's ``excerpts`` are ``{record, at, quote, lang, translation}`` items. Two rules refuse (the record is one the entity
cites or rests on, ADR 0081; ``at`` reads as a position), two advise (a cited record with something to quote has no excerpt; a quote
is not in the record's text). Each is stated here once: ``ValidationService.validate_entity`` runs them, so a
write and the doctor cannot disagree (ADR 0052). A quote is never refused: the text may be a projection the
converter has not written yet, and a transcript is read as the owner's tool wrote it.

The text a quote is checked against is read through :class:`~a2kay.services.content_checks.NameIndex`, the way
a link's label is: the store's at write time, the walked files in the doctor.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast

from lean_wire import is_empty

from a2kay.core.link import Link
from a2kay.services.findings import Finding
from a2kay.vaultfiles.projection import readable

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from a2kay.core.entity import AttachmentEntry, Entity
    from a2kay.core.schema import EntityType

#: The inline kind an ``excerpts`` field lists, and the field its ``record`` must be among.
EXCERPT_KIND = "excerpt"
CITED = "derived_from"
#: The links an excerpt's ``record`` may also be among: what the entity rests on (ADR 0081 item 5). Only ``derived_from``
#: is owed an excerpt; these records may be quoted, never demanded.
RESTED_ON = ("evidence", "counter_evidence")
#: The escape field a judgement gives one reason in when it cites a record and quotes none of it (ADR 0072).
NO_EXCERPT = "no_excerpt"

#: A recording position (``1:02:33``, ``4:07``), a message (``#12``), a page (``p.3``), text lines (``L246``,
#: ``L246-263``) or a commit, optionally with lines (``@a1b2c3d``, ``@a1b2c3d:L10-12``).
_LINES = r"L\d+(?:-\d+)?"
_AT = re.compile(rf"^(?:\d+:[0-5]\d:[0-5]\d|\d{{1,3}}:[0-5]\d|#\d+|p\.\d+|{_LINES}|@[0-9a-f]{{7,40}}(?::{_LINES})?)$")
AT_FORMS = "H:MM:SS or M:SS (a recording), #n (a message), p.n (a page) Ln / Ln-m (text lines) or @sha / @sha:Ln-m (a commit)"


@dataclass(frozen=True)
class RecordText:
    """What a cited record offers to quote from: it has a transcript or a written projection, and the
    text of it when that can be read (``None`` for a file nothing reads as prose, or one not there)."""

    text: str | None


def at_error(at: str) -> str | None:
    """Why ``at`` is no position, or ``None`` when it reads as one."""
    if _AT.match(at.strip()):
        return None
    return f"{at!r} does not read as {AT_FORMS}"


def normalized(text: str) -> str:
    """``text`` as a quote is compared: case-folded, whitespace collapsed."""
    return " ".join(text.split()).casefold()


def quote_in(quote: str, text: str) -> bool:
    """Whether ``quote`` is in ``text``, ignoring case and whitespace. An empty quote asks nothing."""
    needle = normalized(quote)
    return not needle or needle in normalized(text)


def record_text_of(kind: str, entries: Sequence[AttachmentEntry], folder: Path) -> RecordText | None:
    """The quotable text of a record of ``kind`` holding ``entries`` in ``folder``, or ``None`` when it has
    none: a conversation's transcript, or the written projection of a source or doc."""
    if kind == "conversation":
        chosen = [e for e in entries if e.role == "transcript"]
    elif kind in ("source", "doc"):
        chosen = [e for e in entries if e.projection is not None and e.projection.status == "done"]
    else:
        return None
    if not chosen:
        return None
    texts = [t for e in chosen if (t := readable(folder, e)) is not None]
    return RecordText("\n".join(texts) if texts else None)


def _anchor(link: object) -> str | None:
    if not isinstance(link, Link):
        return None
    return link.ref.anchor if link.ref is not None else link.text or None


def _excerpt_field(schema: EntityType) -> str | None:
    return next((f.name for f in schema.fields if f.node_kind == EXCERPT_KIND), None)


def _items(fields: Mapping[str, object], name: str) -> list[Mapping[str, object]]:
    raw = fields.get(name)
    items: list[object] = cast("list[object]", raw) if isinstance(raw, list) else []
    return [cast("Mapping[str, object]", i) for i in items if isinstance(i, dict)]


def _cited(fields: Mapping[str, object]) -> list[str]:
    return _anchors(fields, CITED)


def _anchors(fields: Mapping[str, object], name: str) -> list[str]:
    """The records ``name`` (a link field) holds, as the anchors a quote's ``record`` is compared with."""
    raw = fields.get(name)
    values = cast("list[object]", raw) if isinstance(raw, list) else [raw]
    return [a for v in values if (a := _anchor(v)) is not None]


def _quotable(fields: Mapping[str, object]) -> list[str]:
    """Every record an excerpt may name: the ones the entity was stated in, then the ones it rests on."""
    return list(dict.fromkeys([*_cited(fields), *(a for f in RESTED_ON for a in _anchors(fields, f))]))


def refusals(schema: EntityType, fields: Mapping[str, object]) -> list[Finding]:
    """``invalid_value`` for an excerpt of a record the entity neither cites nor rests on, and for an ``at`` that is no position."""
    name = _excerpt_field(schema)
    if name is None:
        return []
    cited = _quotable(fields)
    out: list[Finding] = []
    for i, item in enumerate(_items(fields, name)):
        record = _anchor(item.get("record"))
        if record is not None and record not in cited:
            held = ", ".join(cited) or "none"
            reason = (
                f"{name}.{i}.record: {record} is not one of {CITED}, {' or '.join(RESTED_ON)} ({held}); "
                f"cite it in {CITED}, or excerpt a record that is"
            )
            out.append(Finding("invalid_value", reason, field=name))
        at = item.get("at")
        if isinstance(at, str) and not is_empty(at) and (why := at_error(at)) is not None:
            out.append(Finding("invalid_value", f"{name}.{i}.at: {why}", field=name))
    return out


def _escape_reasons(schema: EntityType) -> str:
    """The closed set of reasons ``no_excerpt`` takes, as the kind declares it."""
    spec = next((f for f in schema.fields if f.name == NO_EXCERPT), None)
    return ", ".join(spec.enum or ()) if spec is not None else ""


def _received(name: str, items: Sequence[Mapping[str, object]]) -> str:
    """What the write got in ``name``, so a refusal never reads as if the excerpts were not seen."""
    if not items:
        return f"no {name} given"
    records = dict.fromkeys(a if (a := _anchor(i.get("record"))) is not None else "no record" for i in items)
    return f"{len(items)} {name} given, for {', '.join(records)}"


class NameIndex(Protocol):
    """What the label rule reads about the entities a link names.

    ``entity`` is the entity at an anchored ``type/id`` (``None`` for none: a waiting link is
    another rule's); ``holders`` the anchors of every entity answering to a name, case-folded.
    """

    def entity(self, ref: str) -> Entity | None: ...

    @property
    def vault(self) -> Path | None:
        """The vault's root, so a local path inside it is not outside it; ``None`` when unknown (every local path is then outside)."""
        ...

    def holders(self, name: str) -> set[str]: ...

    def first_name_holders(self, first_name: str) -> dict[str, str]:
        """The persons whose name starts with ``first_name`` and goes on: ``{type/id: title}``, for the ambiguous-name rule."""
        ...

    def record_text(self, ref: str) -> RecordText | None:
        """What the record at ``type/id`` offers to quote (ADR 0065); ``None`` when it has no transcript or projection."""
        ...


def advice(entity: Entity, schema: EntityType, names: NameIndex | None) -> list[Finding]:
    """``excerpt_missing`` for a cited record with something to quote and no excerpt, ``quote_not_found`` for a
    quote its text lacks. Needs ``names`` to read the records; without them there is nothing to say.

    An entity that gives a reason in ``no_excerpt`` (a closed set, ADR 0072) has no gap to name. A write
    refuses a gap on a conversation (``ValidationService.validate_entity``); the doctor counts the old ones."""
    name = _excerpt_field(schema)
    if names is None or name is None:
        return []
    items = _items(entity.fields, name)
    excerpted = {a for i in items if (a := _anchor(i.get("record"))) is not None}
    out: list[Finding] = []
    escaped = not is_empty(entity.fields.get(NO_EXCERPT))
    for anchor in () if escaped else dict.fromkeys(_cited(entity.fields)):
        if anchor not in excerpted and names.record_text(anchor) is not None:
            reason = (
                f"{anchor}: holds text to point at and no {name} names the passage ({_received(name, items)}); "
                f"add {name}: [{{record: {anchor}, at, quote}}] in `fields`, "
                f"or if none can be quoted say why in {NO_EXCERPT}: one of {_escape_reasons(schema)}"
            )
            out.append(Finding("excerpt_missing", reason, field=name, facts={"record": anchor}))
    for i, item in enumerate(items):
        quote, record = item.get("quote"), _anchor(item.get("record"))
        if not isinstance(quote, str) or is_empty(quote) or record is None:
            continue
        held = names.record_text(record)
        if held is not None and held.text is not None and not quote_in(quote, held.text):
            reason = f"{record}: {name}.{i}.quote {quote!r} is not in its text; quote it as the record has it, or leave it out"
            out.append(Finding("quote_not_found", reason, field=name))
    return out


__all__ = [
    "AT_FORMS",
    "CITED",
    "EXCERPT_KIND",
    "NO_EXCERPT",
    "RESTED_ON",
    "RecordText",
    "advice",
    "at_error",
    "quote_in",
    "record_text_of",
    "refusals",
]
