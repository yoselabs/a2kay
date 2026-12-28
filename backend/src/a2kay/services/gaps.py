from __future__ import annotations

from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.services.content_checks import ContentFinding, link_anchors, short_ref

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType

_STRONG = frozenset({"documented", "measured"})
_CITING = ("evidence", "counter_evidence", "derived_from")
_RESTS_ON = ("evidence", "depends_on")


def _live(entity: Entity, schema: EntityType | None) -> bool:
    status = next((f for f in schema.fields if f.name == "status"), None) if schema is not None else None
    live = (status.classes or {}).get("live", ()) if status is not None else ()
    return entity.fields.get("status") in live


def unsupported(entity: Entity) -> str | None:
    if entity.type == "observation" and entity.fields.get("strength") in _STRONG and is_empty(entity.fields.get("excerpts")):
        return f"strength {entity.fields['strength']} and no excerpt names where in a record it stands"
    if entity.type == "assessment" and entity.fields.get("status") == "supported" and is_empty(entity.fields.get("evidence")):
        return "supported, and no evidence"
    return None


def _stale(entity: Entity, by_ref: Mapping[str, Entity]) -> list[str]:
    written = entity.meta.updated if entity.meta is not None else None
    if written is None:
        return []
    out: list[str] = []
    for name in _CITING:
        for anchor in sorted(link_anchors(entity.fields.get(name))):
            cited = by_ref.get(anchor)
            changed = cited.meta.updated if cited is not None and cited.meta is not None else None
            if changed is not None and changed > written:
                when = f"{changed:%Y-%m-%dT%H:%M:%SZ} after this was written {written:%Y-%m-%dT%H:%M:%SZ}"
                out.append(f"{short_ref(entity)}: {name} {anchor} changed {when}")
    return out


def _done(entity: Entity, schema: EntityType | None) -> bool:
    status = next((f for f in schema.fields if f.name == "status"), None) if schema is not None else None
    done = (status.classes or {}).get("done", ()) if status is not None else ()
    return entity.fields.get("status") in done


def _cites_done(entity: Entity, schemas: Mapping[str, EntityType], by_ref: Mapping[str, Entity]) -> list[str]:
    out: list[str] = []
    for name in _RESTS_ON:
        for anchor in sorted(link_anchors(entity.fields.get(name))):
            cited = by_ref.get(anchor)
            if cited is not None and cited.type == "assessment" and _done(cited, schemas.get(cited.type)):
                out.append(f"{short_ref(entity)}: {name} {anchor} is {cited.fields.get('status')}: repoint it or say why it still stands")
    return out


def _conflicts(entities: Sequence[Entity], schemas: Mapping[str, EntityType], by_ref: Mapping[str, Entity]) -> list[ContentFinding]:
    out: list[ContentFinding] = []
    seen: set[frozenset[str]] = set()
    for entity in sorted(entities, key=short_ref):
        if entity.type != "assessment" or not _live(entity, schemas.get(entity.type)):
            continue
        for anchor in sorted(link_anchors(entity.fields.get("contradicts"))):
            other = by_ref.get(anchor)
            pair = frozenset({short_ref(entity), anchor})
            if other is None or pair in seen or not _live(other, schemas.get(other.type)):
                continue
            seen.add(pair)
            refs = ", ".join(sorted(pair))
            out.append(ContentFinding("gap_conflict", entity.type, f"{refs}: both live and one contradicts the other"))
    return out


def gap_findings(entities: Sequence[Entity], schemas: Mapping[str, EntityType]) -> list[ContentFinding]:
    by_ref = {short_ref(e): e for e in entities}
    out: list[ContentFinding] = []
    for entity in sorted(entities, key=short_ref):
        if (why := unsupported(entity)) is not None:
            out.append(ContentFinding("gap_unsupported", entity.type, f"{short_ref(entity)}: {why}"))
        out.extend(ContentFinding("gap_stale_evidence", entity.type, reason) for reason in _stale(entity, by_ref))
        out.extend(ContentFinding("gap_cites_done", entity.type, reason) for reason in _cites_done(entity, schemas, by_ref))
    out.extend(_conflicts(entities, schemas, by_ref))
    return out


__all__ = ["gap_findings"]
