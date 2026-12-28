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

EXCERPT_KIND = "excerpt"
CITED = "derived_from"
RESTED_ON = ("evidence", "counter_evidence")
NO_EXCERPT = "no_excerpt"

_LINES = r"L\d+(?:-\d+)?"
_AT = re.compile(rf"^(?:\d+:[0-5]\d:[0-5]\d|\d{{1,3}}:[0-5]\d|#\d+|p\.\d+|{_LINES}|@[0-9a-f]{{7,40}}(?::{_LINES})?)$")
AT_FORMS = "H:MM:SS or M:SS (a recording), #n (a message), p.n (a page) Ln / Ln-m (text lines) or @sha / @sha:Ln-m (a commit)"


@dataclass(frozen=True)
class RecordText:
    """What a cited record offers to quote from: it has a transcript or a written projection, and the
    text of it when that can be read (``None`` for a file nothing reads as prose, or one not there).
    """

    text: str | None


def at_error(at: str) -> str | None:
    if _AT.match(at.strip()):
        return None
    return f"{at!r} does not read as {AT_FORMS}"


def normalized(text: str) -> str:
    return " ".join(text.split()).casefold()


def quote_in(quote: str, text: str) -> bool:
    needle = normalized(quote)
    return not needle or needle in normalized(text)


def record_text_of(kind: str, entries: Sequence[AttachmentEntry], folder: Path) -> RecordText | None:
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
    raw = fields.get(name)
    values = cast("list[object]", raw) if isinstance(raw, list) else [raw]
    return [a for v in values if (a := _anchor(v)) is not None]


def _quotable(fields: Mapping[str, object]) -> list[str]:
    return list(dict.fromkeys([*_cited(fields), *(a for f in RESTED_ON for a in _anchors(fields, f))]))


def refusals(schema: EntityType, fields: Mapping[str, object]) -> list[Finding]:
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
    spec = next((f for f in schema.fields if f.name == NO_EXCERPT), None)
    return ", ".join(spec.enum or ()) if spec is not None else ""


def _received(name: str, items: Sequence[Mapping[str, object]]) -> str:
    if not items:
        return f"no {name} given"
    records = dict.fromkeys(a if (a := _anchor(i.get("record"))) is not None else "no record" for i in items)
    return f"{len(items)} {name} given, for {', '.join(records)}"


class NameIndex(Protocol):
    def entity(self, ref: str) -> Entity | None: ...

    @property
    def vault(self) -> Path | None: ...

    def holders(self, name: str) -> set[str]: ...

    def first_name_holders(self, first_name: str) -> dict[str, str]: ...

    def record_text(self, ref: str) -> RecordText | None: ...


def advice(entity: Entity, schema: EntityType, names: NameIndex | None) -> list[Finding]:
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
