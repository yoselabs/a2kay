"""The doctor's cross-entity pass: twins, shadowed names, near duplicates, sources given up."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from any_markdown import ATX_HEADING_RE

from a2kay.core.uri import resolution_key
from a2kay.core.vault.vault_format import PREDATES_PROVENANCE
from a2kay.services.content_checks.name_rules import intended_shadows
from a2kay.services.content_checks.names import (
    ANCHOR,
    aliases_of,
    handle_label,
    link_anchors,
    names_of,
    normalized_title,
    short_ref,
    words,
)
from a2kay.services.content_checks.text_findings import OBSERVATION_RULE

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.schema import CheckName, EntityType, NoveltySpec

#: A body shorter than this is a template or a stub; two of them agreeing says nothing.
MIN_DUPLICATE_BODY = 200


#: Two titles whose word sets overlap this much (Jaccard) say one thing (ADR 0055).
NEAR_DUPLICATE = 0.6


@dataclass(frozen=True)
class ContentFinding:
    """One cross-entity finding: its check, the kind it is about, and a reason naming the entities."""

    check: CheckName
    type: str
    reason: str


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


# --- the doctor's cross-entity pass ------------------------------------------------------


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


def given_keys(entity: Entity, schema: EntityType | None) -> dict[str, str]:
    """``folded key -> the name as written`` for each alias and handle: the names an author gives,
    which ADR 0050 makes unique in their scope. A title is a description, not a given name."""
    names = [*aliases_of(entity), *([label] if (label := handle_label(entity, schema)) else [])]
    return {resolution_key(n).casefold(): n for n in names}


def name_findings(entities: Sequence[Entity], schemas: Mapping[str, EntityType]) -> list[ContentFinding]:
    """The two ways a given name stops meaning one thing from where it is written (ADR 0050).

    A name sits in the scope of its entity's parent. ``duplicate_alias``: an entity's alias or handle
    is a name another entity under the same parent answers to (its title, alias or handle), so a link
    by that name from inside the scope is ambiguous. ``shadowed_name``: an alias or handle that an
    entity in a scope around it also answers to; from inside the scope the name means the inner one,
    which is advice. Titles alone are never compared: nobody writes a sixty-character title as a link.
    """
    scope_of = {short_ref(e): (e.parent.anchor if e.parent is not None else "") for e in entities}

    def around(scope: str) -> list[str]:
        """The scopes outside ``scope``, nearest first, ending at the vault root; none for the root itself."""
        out: list[str] = []
        while scope:
            scope = scope_of.get(scope, "")
            out.append(scope)
        return out

    answers: dict[tuple[str, str], list[Entity]] = {}
    for entity in entities:
        schema = schemas.get(entity.type)
        keys = {resolution_key(n).casefold() for n in names_of(entity, schema)}
        for key in keys:
            answers.setdefault((scope_of[short_ref(entity)], key), []).append(entity)
    out: list[ContentFinding] = []
    for (scope, key), holders in sorted(answers.items()):
        named = [e for e in holders if key in given_keys(e, schemas.get(e.type))]
        if len(holders) > 1 and named:
            refs = ", ".join(sorted(short_ref(e) for e in holders))
            name = given_keys(named[0], schemas.get(named[0].type))[key]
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
        intended = intended_shadows(entity.fields.get("shadows"))
        for key, name in given_keys(entity, schemas.get(entity.type)).items():
            if key in intended:
                continue
            hidden = sorted({short_ref(e) for o in outer for e in answers.get((o, key), ()) if e is not entity})
            if hidden:
                where = scope_of[short_ref(entity)] or "the vault"
                reason = f"{short_ref(entity)}: {name!r} hides {', '.join(hidden)}; from inside {where} that name means {short_ref(entity)}"
                out.append(ContentFinding("shadowed_name", entity.type, reason))
    return out


#: A date a title opens with (``2026-10-14: ``): a filing habit that every title of a session shares, not a likeness.
_LEADING_DATE = re.compile(r"^\s*\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2})?\s*[:\-\u2013\u2014]?\s*")


def title_overlap(first: str | None, second: str | None) -> float:
    """How much two titles say the same words: the Jaccard overlap of their word sets, 0 to 1. A date a title
    opens with is left out of both (a2kay-ba8o.15): ``2026-10-14: pump failed`` and ``2026-10-21: lamp flickered`` share nothing."""
    a, b = words(_LEADING_DATE.sub("", first or "")), words(_LEADING_DATE.sub("", second or ""))
    return len(a & b) / len(a | b) if a and b else 0.0


def near_duplicate_reason(other: str, novelty: NoveltySpec) -> str:
    """What a ``near_duplicate`` says to do, at write and in the doctor: one speaker's one point is one entity."""
    seen = f" and set {novelty.seen}" if novelty.seen else ""
    return (
        f"{other} has the same {novelty.speaker} and nearly this title; if it is the same point, update that one "
        f"instead (add this record to its derived_from{seen}) and retire this one ({OBSERVATION_RULE})"
    )


def near_duplicates(entities: Sequence[Entity], schemas: Mapping[str, EntityType]) -> list[ContentFinding]:
    """``near_duplicate`` pairs of each kind that declares ``novelty`` (ADR 0055): one speaker, titles that
    overlap at least :data:`NEAR_DUPLICATE`, and no link from either to the other (a ``restates`` or a
    ``superseded_by`` says the two are known to be two). The list a later take-up job reads."""
    out: list[ContentFinding] = []
    by_speaker: dict[tuple[str, str], list[Entity]] = {}
    for entity in entities:
        schema = schemas.get(entity.type)
        if schema is None or schema.novelty is None:
            continue
        for anchor in link_anchors(entity.fields.get(schema.novelty.speaker)):
            by_speaker.setdefault((entity.type, anchor), []).append(entity)
    seen: set[tuple[str, str]] = set()
    for (kind, _speaker), group in sorted(by_speaker.items()):
        novelty = cast("NoveltySpec", schemas[kind].novelty)
        for i, first in enumerate(group):
            for second in group[i + 1 :]:
                pair = tuple(sorted((short_ref(first), short_ref(second))))
                if pair in seen or title_overlap(first.title, second.title) < NEAR_DUPLICATE or _linked(first, second):
                    continue
                seen.add((pair[0], pair[1]))
                out.append(ContentFinding("near_duplicate", kind, f"{pair[1]}: {near_duplicate_reason(pair[0], novelty)}"))
    return out


def _named_records(reason: str, kinds: Collection[str]) -> list[str]:
    """The ``type/id`` records ``reason`` names (a ``[[…]]`` or a bare ref of a registered kind), in order, once each."""
    found = [m[1].strip() for m in ANCHOR.finditer(reason) if "/" in m[1]]
    if kinds:
        bare = re.compile(r"(?<![\w/\[])(" + "|".join(re.escape(k) for k in sorted(kinds, key=len, reverse=True)) + r")/([\w][\w.:-]*[\w])")
        found += [f"{m[1]}/{m[2]}" for m in bare.finditer(reason)]
    return list(dict.fromkeys(found))


def sources_lost(entities: Sequence[Entity], kinds: Collection[str] = ()) -> list[ContentFinding]:
    """``source_lost``: an entity saying why it cites no source (ADR 0062), one finding each, so the
    doctor's count is the list the owner works down. A reason that names candidate records is not lost,
    it is a source to pick: ``source_unpicked``, listed apart (a2kay-6x01.30)."""
    out: list[ContentFinding] = []
    for entity in entities:
        why = entity.fields.get("source_lost")
        if isinstance(why, str) and why.strip():
            reason = " ".join(why.split())
            check: CheckName = "provenance_predates" if reason == PREDATES_PROVENANCE else "source_lost"
            named = _named_records(reason, kinds) if check == "source_lost" else list[str]()
            if named:
                could = ", ".join(named)
                text = f"{short_ref(entity)}: source unpicked: could be {could}; pick one into derived_from and drop source_lost ({reason})"
                out.append(ContentFinding("source_unpicked", entity.type, text))
            else:
                out.append(ContentFinding(check, entity.type, f"{short_ref(entity)}: source lost: {reason}"))
    return out


def _linked(first: Entity, second: Entity) -> bool:
    """Whether either entity's fields link the other."""
    a, b = short_ref(first), short_ref(second)
    return any(b in link_anchors(v) for v in first.fields.values()) or any(a in link_anchors(v) for v in second.fields.values())


def content_findings(entities: Sequence[Entity], schemas: Mapping[str, EntityType]) -> list[ContentFinding]:
    """The doctor's cross-entity findings over ``entities``, in a stable order. The one-entity rules
    are :func:`entity_findings`, which the doctor runs through ``validate_entity``."""
    out = name_findings(entities, schemas)
    for how, members in duplicate_groups(entities):
        refs = ", ".join(sorted(short_ref(e) for e in members))
        check: CheckName = "duplicate_entity" if how == "same title" else "duplicate_body"
        out.append(ContentFinding(check, members[0].type, f"{refs}: {how}"))
    out.extend(near_duplicates(entities, schemas))
    out.extend(sources_lost(entities, schemas.keys()))
    return out
