"""One entity against the content rules (:func:`entity_findings`), and the ``extra`` rule it runs."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from lean_wire import is_empty

from a2kay.core.link import Link
from a2kay.core.schema.lists import item_field_specs
from a2kay.services.content_checks.evidence_rules import circular_evidence, stage_findings, unbacked_project_findings
from a2kay.services.content_checks.name_rules import ambiguous_name_findings, label_finding, unmatched_speaker_findings
from a2kay.services.content_checks.names import anchored_links, short_ref
from a2kay.services.content_checks.text_findings import local_path_findings, path_links, standalone_findings, title_findings
from a2kay.services.excerpts import advice as excerpt_advice
from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.services.excerpts import NameIndex


def entity_findings(
    entity: Entity,
    schema: EntityType,
    schemas: Mapping[str, EntityType],
    names: NameIndex | None,
    *,
    held: Entity | None = None,
    item_list: Entity | None = None,
) -> list[Finding]:
    """The content rules one entity breaks, each with its fix: a title holding markup, a link to a file
    path, a label naming something other than its target, a declared field's value in ``extra``. The
    label rule needs ``names``; without one (a single file read off disk) it is skipped.

    ``held`` is the entity as stored before a write: a label it already held is not the write's to
    answer for (its target may have been renamed since; ``admin resync_link_names`` mends it), so only
    the labels a write adds are judged. The doctor passes none and judges every one. ``item_list`` is the
    list a ``list_item`` sits in, whose ``item_fields`` its fields come from."""
    out = title_findings(entity)
    out.extend(
        Finding(
            "path_link",
            f"body: [{link.label}]({link.target}) links a file, which is no edge; link the entity as [[type/id|label]]",
            field="body",
            facts={"target": link.target},
        )
        for link in path_links(entity.body)
    )
    if names is not None:
        before = set(anchored_links(held, schema)) if held is not None else set()
        for target_ref, label, where in anchored_links(entity, schema):
            if (target_ref, label, where) in before:
                continue
            target = names.entity(target_ref)
            if target is not None and not (entity.id and target_ref == short_ref(entity)):
                out.extend(label_finding(target, label, where, names, schemas.get(target.type)))
    out.extend(extra_findings(entity, schema, item_list))
    out.extend(standalone_findings(entity, schema))
    out.extend(ambiguous_name_findings(entity, schema, names, held))
    out.extend(unmatched_speaker_findings(entity, schema))
    out.extend(excerpt_advice(entity, schema, names))
    out.extend(circular_evidence(entity, names))
    out.extend(stage_findings(entity, schema, names))
    out.extend(unbacked_project_findings(entity, names, held))
    out.extend(local_path_findings(entity, names))
    return out


def extra_known_keys(entity: Entity, schema: EntityType) -> Iterable[tuple[str, str, str]]:
    """``(where, key, "empty" | "different")`` for each key in ``extra`` that is a declared field of the kind holding something else."""
    declared = {f.name for f in schema.fields} - {"extra"}
    extra = entity.fields.get("extra")
    if not isinstance(extra, dict):
        return
    mapping = cast("dict[str, object]", extra)
    for key, value in mapping.items():
        if key not in declared or is_empty(value):
            continue
        current = entity.fields.get(key)
        if is_empty(current):
            yield "extra", key, "empty"
        elif _comparable(current) != _comparable(value):
            yield "extra", key, "different"


def extra_findings(entity: Entity, schema: EntityType, item_list: Entity | None = None) -> list[Finding]:
    """``known_key_in_extra``: a declared field's value parked in ``extra``. When the field would not
    take the value (an enum that does not list it), moving it is no fix: say so, and what it takes.
    A field its list's ``item_fields`` declare is named so, with all of them: nothing else says
    that an item's list gives it fields."""
    specs = {f.name: f for f in schema.fields}
    extra = cast("dict[str, object]", entity.fields.get("extra") or {})
    item_fields = [f.name for f in item_field_specs(item_list.fields)] if item_list is not None else []
    out: list[Finding] = []
    for where, key, how in extra_known_keys(entity, schema):
        value = extra[key]
        allowed = specs[key].allowed_values
        if allowed is not None and not (isinstance(value, str) and value in allowed):
            reason = (
                f"{where}.{key}: {value!r} sits in extra under the declared field {key}, which takes only {', '.join(allowed)}; "
                f"map it to one of those in {key}, or keep it in extra under another name"
            )
            out.append(Finding("known_key_in_extra", reason, field="extra", facts={"key": key, "allowed": list(allowed)}))
            continue
        fix = f"move it to {key}" if how == "empty" else f"{key} holds another value: keep one, in {key}"
        reason = f"{where}.{key}: a value for the declared field {key} belongs in {key}, not extra; {fix}"
        facts: dict[str, object] = {"key": key}
        if item_list is not None and key in item_fields:
            reason += (
                f". {key} is one of the item_fields of {short_ref(item_list)} ({', '.join(item_fields)}): an item's own top-level field"
            )
            facts["item_fields"] = item_fields
        out.append(Finding("known_key_in_extra", reason, field="extra", facts=facts))
    return out


def _comparable(value: object) -> object:
    if isinstance(value, Link):
        return value.anchor
    if isinstance(value, list):
        return [_comparable(v) for v in cast("list[object]", value)]
    if isinstance(value, dict):
        return {str(k): _comparable(v) for k, v in cast("dict[object, object]", value).items()}
    return str(value).strip()
