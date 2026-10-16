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
from a2kay.core.uri import resolution_key

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.schema import CheckName, EntityType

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
    """``type/id``, canonical — how a finding and a link anchor name an entity."""
    return f"{entity.ref.type}/{entity.ref.id}"


def _words(text: str) -> set[str]:
    return {w.casefold() for w in _WORD.findall(text)}


def _names(entity: Entity) -> list[str]:
    aliases = entity.fields.get("aliases")
    alias_list: list[str] = [str(a) for a in cast("list[object]", aliases)] if isinstance(aliases, list) else []
    return [n for n in (entity.title, *alias_list) if n]


def _keys(entity: Entity) -> set[str]:
    return {resolution_key(n) for n in (*_names(entity), entity.id, short_ref(entity))}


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
                yield f"{value.ref.type}/{value.ref.id}", value.text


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
    """``(where, key, "empty" | "different")`` for each key in ``extra`` (or its
    ``k_frontmatter``) that is a declared field of the kind holding something else."""
    declared = {f.name for f in schema.fields} - {"extra"}
    extra = entity.fields.get("extra")
    if not isinstance(extra, dict):
        return
    mapping = cast("dict[str, Any]", extra)
    places: list[tuple[str, Mapping[str, Any]]] = [("extra", mapping)]
    nested = mapping.get("k_frontmatter")
    if isinstance(nested, dict):
        places.append(("extra.k_frontmatter", cast("dict[str, Any]", nested)))
    for where, values in places:
        for key, value in values.items():
            if key not in declared or is_empty(value):
                continue
            current = entity.fields.get(key)
            if is_empty(current):
                yield where, key, "empty"
            elif _comparable(current) != _comparable(value):
                yield where, key, "different"


def _mislabelled(target: Entity | None, label: str, owner: Mapping[str, set[str]]) -> bool:
    """Whether ``label`` shows a link to ``target`` as something it is not."""
    if target is None or resolution_key(label) in _keys(target):
        return False  # a broken link is another check's; a label that is one of its names is fine
    shares = _words(label) & set().union(*(_words(n) for n in (*_names(target), target.id)))
    elsewhere = owner.get(resolution_key(label), set()) - {short_ref(target)}
    return not shares or bool(elsewhere)


def content_findings(entities: Sequence[Entity], schemas: Mapping[str, EntityType]) -> list[ContentFinding]:
    """Every content finding over ``entities``, in a stable order."""
    out: list[ContentFinding] = []
    by_ref = {short_ref(e): e for e in entities}
    owner: dict[str, set[str]] = {}
    for entity in entities:
        for key in _keys(entity):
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
            if _mislabelled(by_ref.get(target_ref), label, owner)
        )
        if schema is not None:
            for where, key, how in extra_known_keys(entity, schema):
                reason = f"{ref}: {where}.{key} holds a value for the declared field {key}, which is {how}"
                out.append(ContentFinding("known_key_in_extra", entity.type, reason))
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
    "normalized_title",
    "path_links",
    "short_ref",
]
