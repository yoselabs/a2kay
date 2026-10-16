"""Content the write rules let through — the doctor's content checks (content-homes D3).

A vault can satisfy every write rule and still read badly: a title that is absent or holds
link markup, a body that links a file path the graph cannot see, a link whose label names
a different entity, two entities that are one, a fact parked in ``extra`` beside the
declared field that should hold it. ``validate_vault`` said 0 findings on a vault with all
of these. Each is a pure function over the entities the doctor already read; no kind is
named here, and a code span or fenced block is never read as a link.

:func:`duplicate_groups` and :func:`path_links` are shared with the content lift, which
proposes survivors and rewrites links from the same findings.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from any_markdown import ATX_HEADING_RE, Markdown
from lean_wire import is_empty

from a2kay.core.link import Link
from a2kay.core.uri import canonical_id, resolution_key

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.schema import CheckName, EntityType
    from a2kay.core.uri import EntityURI

#: A body shorter than this is a template or a stub; two of them agreeing says nothing.
MIN_DUPLICATE_BODY = 200

_MARKUP = ("[[", "](", "|")
#: ``[label](target)`` — a markdown link. Images (``![…]``) are excluded by the caller.
_MD_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]+)\)")
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class ContentFinding:
    """One finding: its check, the kind it is about, and a reason naming the entity."""

    check: CheckName
    type: str
    reason: str


@dataclass(frozen=True)
class PathLink:
    """A prose markdown link to a ``.md`` path: what it shows, where it points, where it is."""

    label: str
    target: str
    span: tuple[int, int]


def normalized_title(title: str | None) -> str:
    """The title two entities are compared by: case-folded, whitespace collapsed."""
    return " ".join((title or "").split()).casefold()


def body_digest(body: str) -> str | None:
    """A digest of a non-trivial body, whitespace-insensitive; ``None`` for a short one, or for
    one that says nothing beyond its headings (a stub: the title and nothing under it)."""
    prose = [line for line in body.splitlines() if line.strip() and not ATX_HEADING_RE.match(line)]
    collapsed = " ".join(body.split())
    if not prose:
        return None
    if len(collapsed) < MIN_DUPLICATE_BODY:
        return None
    return hashlib.sha256(collapsed.encode()).hexdigest()


def path_links(body: str) -> list[PathLink]:
    """Every markdown link in prose whose target is a ``.md`` path, not a URL."""
    doc = Markdown(body)
    out: list[PathLink] = []
    for match in _MD_LINK.finditer(body):
        start = match.start()
        if (start > 0 and body[start - 1] == "!") or doc.is_code(start):
            continue
        target = match.group(2)
        path = target.split("#", 1)[0]
        if _SCHEME.match(target) or not path.lower().endswith(".md"):
            continue
        out.append(PathLink(label=match.group(1), target=target, span=(start, match.end())))
    return out


def short_ref(entity: Entity) -> str:
    """The qualified ref, canonical — how a finding and a link anchor name an entity."""
    return entity.ref.anchor


def _words(text: str) -> set[str]:
    """The words of ``text``, case-folded; a number is its canonical form, so ``0007`` and ``7`` are one word."""
    return {canonical_id(word.casefold()) for word in cast("list[str]", _WORD.findall(text))}


def _names(entity: Entity) -> list[str]:
    aliases = entity.fields.get("aliases")
    alias_list: list[str] = [str(a) for a in cast("list[object]", aliases)] if isinstance(aliases, list) else []
    return [n for n in (entity.title, *alias_list) if n]


def _keys(entity: Entity, schema: EntityType | None) -> set[str]:
    return {resolution_key(n) for n in (*_names(entity), entity.id, short_ref(entity), *filter(None, [handle_label(entity, schema)]))}


def _anchored_links(entity: Entity, schema: EntityType | None) -> Iterable[tuple[str, str]]:
    """``(type/id, label)`` for every anchored link with a label: body, then link fields."""
    for link in Markdown(entity.body).wikilinks:
        if link.name and "/" in link.anchor:
            yield resolution_key(link.anchor), link.name
    for spec in schema.fields if schema is not None else ():
        if spec.link_target is None:
            continue
        raw = entity.fields.get(spec.name)
        values = cast("list[object]", raw) if isinstance(raw, list) else [raw]
        for value in values:
            if isinstance(value, Link) and value.ref is not None and value.text:
                yield value.ref.anchor, value.text


def duplicate_groups(entities: Sequence[Entity]) -> list[tuple[str, list[Entity]]]:
    """Groups of one kind that look like one entity: ``("same title" | "same body", members)``.

    Same title counts under one parent only (two calls titled alike under different
    projects are two calls); the same non-trivial body counts anywhere in the kind.
    """
    by_title: dict[tuple[str, str, str], list[Entity]] = {}
    by_body: dict[tuple[str, str], list[Entity]] = {}
    for entity in entities:
        title = normalized_title(entity.title)
        if title:
            by_title.setdefault((entity.type, str(entity.parent or ""), title), []).append(entity)
        digest = body_digest(entity.body)
        if digest is not None:
            by_body.setdefault((entity.type, digest), []).append(entity)
    groups = [("same title", members) for members in by_title.values() if len(members) > 1]
    seen = {frozenset(short_ref(e) for e in members) for _, members in groups}
    groups.extend(
        ("same body", members) for members in by_body.values() if len(members) > 1 and frozenset(short_ref(e) for e in members) not in seen
    )
    return groups


def _comparable(value: object) -> Any:
    if isinstance(value, Link):
        return value.anchor
    if isinstance(value, list):
        return [_comparable(v) for v in cast("list[object]", value)]
    if isinstance(value, dict):
        return {str(k): _comparable(v) for k, v in cast("dict[object, object]", value).items()}
    return str(value).strip()


def extra_known_keys(entity: Entity, schema: EntityType) -> Iterable[tuple[str, str, str]]:
    """``(where, key, "empty" | "different")`` for each key in ``extra`` that is a declared field of the kind holding something else."""
    declared = {f.name for f in schema.fields} - {"extra"}
    extra = entity.fields.get("extra")
    if not isinstance(extra, dict):
        return
    mapping = cast("dict[str, Any]", extra)
    for key, value in mapping.items():
        if key not in declared or is_empty(value):
            continue
        current = entity.fields.get(key)
        if is_empty(current):
            yield "extra", key, "empty"
        elif _comparable(current) != _comparable(value):
            yield "extra", key, "different"


def _mislabelled(target: Entity | None, label: str, owner: Mapping[str, set[str]], schema: EntityType | None) -> bool:
    """Whether ``label`` shows a link to ``target`` as something it is not.

    A label that is the target's formatted handle counts as naming it: ``ADR 0007`` for the
    seventh decision of its project (ADR 0050), whose title carries no ``0007``.
    """
    if target is None or resolution_key(label) in _keys(target, schema):
        return False  # a broken link is another check's; a label that is one of its names is fine
    shares = _words(label) & set().union(*(_words(n) for n in (*_names(target), target.id)))
    elsewhere = owner.get(resolution_key(label), set()) - {short_ref(target)}
    return not shares or bool(elsewhere)


def handle_label(entity: Entity, schema: EntityType | None) -> str | None:
    """The handle an entity is numbered by under its parent as people write it (``ADR 0007``), else ``None``."""
    return schema.handle_label(entity.fields.get("handle")) if schema is not None else None


def _name_keys(entity: Entity, schema: EntityType | None = None) -> dict[str, str]:
    """``folded key -> the name as written`` for each name (title, alias, handle) the entity answers to."""
    names = [*_names(entity), *([label] if (label := handle_label(entity, schema)) else [])]
    return {resolution_key(n).casefold(): n for n in names}


def name_findings(entities: Sequence[Entity], schemas: Mapping[str, EntityType]) -> list[ContentFinding]:
    """The two ways a name stops meaning one thing from where it is written (ADR 0050).

    A name sits in the scope of its entity's parent. ``duplicate_alias``: two entities under one
    parent answer to the same alias or handle, so a link by that name from inside the scope is
    ambiguous. ``shadowed_name``: an entity answers to a name that an entity in a scope around it
    also answers to; from inside the scope the name means the inner one.
    """
    scope_of = {short_ref(e): (short_ref_of(e.parent) if e.parent is not None else "") for e in entities}

    def around(scope: str) -> list[str]:
        """The scopes outside ``scope``, nearest first, ending at the vault root; none for the root itself."""
        out: list[str] = []
        while scope:
            scope = scope_of.get(scope, "")
            out.append(scope)
        return out

    answers: dict[tuple[str, str], list[Entity]] = {}
    for entity in entities:
        for key in _name_keys(entity, schemas.get(entity.type)):
            answers.setdefault((scope_of[short_ref(entity)], key), []).append(entity)
    out: list[ContentFinding] = []
    for (scope, key), holders in sorted(answers.items()):
        named = [e for e in holders if key in {resolution_key(str(a)).casefold() for a in _aliases(e)} or key == _handle_key(e, schemas)]
        if len(holders) > 1 and named:
            refs = ", ".join(sorted(short_ref(e) for e in holders))
            name = _name_keys(named[0], schemas.get(named[0].type))[key]
            where = scope or "the vault root"
            out.append(
                ContentFinding(
                    "duplicate_alias",
                    named[0].type,
                    f"{refs}: all answer to {name!r} in {where}; an alias or handle is unique in its scope",
                )
            )
    for entity in entities:
        outer = around(scope_of[short_ref(entity)])
        for key, name in _name_keys(entity, schemas.get(entity.type)).items():
            hidden = sorted({short_ref(e) for o in outer for e in answers.get((o, key), ()) if e is not entity})
            if hidden:
                where = scope_of[short_ref(entity)] or "the vault"
                reason = f"{short_ref(entity)}: {name!r} hides {', '.join(hidden)}; from inside {where} that name means {short_ref(entity)}"
                out.append(ContentFinding("shadowed_name", entity.type, reason))
    return out


def _handle_key(entity: Entity, schemas: Mapping[str, EntityType]) -> str | None:
    label = handle_label(entity, schemas.get(entity.type))
    return resolution_key(label).casefold() if label else None


def short_ref_of(ref: EntityURI) -> str:
    return ref.anchor


def _aliases(entity: Entity) -> list[object]:
    aliases = entity.fields.get("aliases")
    return list(cast("list[object]", aliases)) if isinstance(aliases, list) else []


def content_findings(entities: Sequence[Entity], schemas: Mapping[str, EntityType]) -> list[ContentFinding]:
    """Every content finding over ``entities``, in a stable order."""
    out: list[ContentFinding] = []
    by_ref = {short_ref(e): e for e in entities}
    owner: dict[str, set[str]] = {}
    for entity in entities:
        for key in _keys(entity, schemas.get(entity.type)):
            owner.setdefault(key, set()).add(short_ref(entity))
    for entity in entities:
        ref = short_ref(entity)
        schema = schemas.get(entity.type)
        title = entity.title
        if title is None or not title.strip():
            out.append(ContentFinding("title_missing", entity.type, f"{ref}: no title; lists show its id"))
        elif any(mark in title for mark in _MARKUP):
            out.append(ContentFinding("title_markup", entity.type, f"{ref}: the title holds link markup"))
        out.extend(
            ContentFinding("path_link", entity.type, f"{ref}: links the file {link.target}; a file path is no edge")
            for link in path_links(entity.body)
        )
        out.extend(
            ContentFinding(
                "link_label_mismatch", entity.type, f"{ref}: [[{target_ref}|{label}]] — the label names none of {target_ref}'s names"
            )
            for target_ref, label in _anchored_links(entity, schema)
            if _mislabelled(by_ref.get(target_ref), label, owner, schemas.get(by_ref[target_ref].type) if target_ref in by_ref else None)
        )
        if schema is not None:
            for where, key, how in extra_known_keys(entity, schema):
                reason = f"{ref}: {where}.{key} holds a value for the declared field {key}, which is {how}"
                out.append(ContentFinding("known_key_in_extra", entity.type, reason))
    out.extend(name_findings(entities, schemas))
    for how, members in duplicate_groups(entities):
        refs = ", ".join(sorted(short_ref(e) for e in members))
        out.append(ContentFinding("duplicate_entity", members[0].type, f"{refs}: {how}"))
    return out


__all__ = [
    "MIN_DUPLICATE_BODY",
    "ContentFinding",
    "PathLink",
    "body_digest",
    "content_findings",
    "duplicate_groups",
    "extra_known_keys",
    "name_findings",
    "normalized_title",
    "path_links",
    "short_ref",
]
