"""The rules on names and labels: a link's label against its target, a first name that is ambiguous, an alias a write adds."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.uri import resolution_key
from a2kay.services.content_checks.names import (
    aliases_of,
    anchored_links,
    handle_label,
    name_keys,
    names_of,
    shares_a_name_word,
    short_ref,
)
from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.services.excerpts import NameIndex

#: How many names one finding lists; the rest are counted.
_NAMED_LINES = 5


def ambiguous_name_findings(entity: Entity, schema: EntityType, names: NameIndex | None, held: Entity | None) -> list[Finding]:
    """``ambiguous_name``: a value of a ``person_names`` field is one first name that more than one person answers to
    (ADR 0076). A write is judged on the values it adds; the doctor, which passes no ``held``, on every one."""
    if names is None:
        return []
    out: list[Finding] = []
    for spec in schema.fields:
        value = entity.fields.get(spec.name)
        if not spec.person_names or not isinstance(value, (list, tuple, set, frozenset)):
            continue
        before = _strings(held.fields.get(spec.name)) if held is not None else set()
        for name in sorted(_strings(value) - before):
            if len(name.split()) != 1:
                continue
            candidates = names.first_name_holders(name)
            if len(candidates) < _AMBIGUOUS:
                continue
            shown = ", ".join(sorted(candidates.values())[:_NAMED_LINES])
            reason = (
                f"{spec.name}: {name!r} could be {shown}; write the full name of the person who took part "
                f"(the title of their person entity), for example {min(candidates.values())!r}"
            )
            out.append(Finding("ambiguous_name", reason, field=spec.name, facts={"name": name, "candidates": sorted(candidates)}))
    return out


def unmatched_speaker_findings(entity: Entity, schema: EntityType) -> list[Finding]:
    """``unmatched_speaker``: a list of items that each name who a label is (an inline kind with a ``person`` link) holds
    labels with no person (ADR 0076). Advice: the recorder cannot know who ``S1`` is, so the write lands and is told how."""
    out: list[Finding] = []
    for name, labels in schema.unmatched_speakers(entity.fields).items():
        shown = ", ".join(labels)
        reason = (
            f"{name}: {shown} not matched to a person; set `person` on each to the person entity "
            "(`[[person/id]]`) once you know who it is. A full name with no person: create the person first. "
            "`me` is the owner"
        )
        out.append(Finding("unmatched_speaker", reason, field=name, facts={"labels": labels}))
    return out


#: How many persons make a first name ambiguous.
_AMBIGUOUS = 2


def _strings(value: object) -> set[str]:
    items: Iterable[object] = value if isinstance(value, (list, tuple, set, frozenset)) else ()
    return {i.strip() for i in items if isinstance(i, str) and i.strip()}


def label_finding(target: Entity, label: str, where: str, names: NameIndex, schema: EntityType | None) -> list[Finding]:
    """A finding when ``label`` shows a link to ``target`` as something it is not.

    A label that is one of the target's names (title, alias, handle — ``ADR 0007`` for the seventh
    decision of its project, ADR 0050) or its id is fine. So is one with a word of theirs that is not a stopword,
    or a model code written inside one of theirs (``GQ800A`` for ``65GQ800A``). One that shares no such word with
    them, or that is the name of another entity, is not: a label names the target, never its kind, status or source.
    """
    ref = short_ref(target)
    if resolution_key(label) in name_keys(target, schema):
        return []
    known = names_of(target, schema)
    shares = shares_a_name_word(label, (*known, target.id))
    elsewhere = sorted(names.holders(label) - {ref})
    if shares and not elsewhere:
        return []
    title = f"title {target.title!r}" if target.title else "no title"
    aliases = ", ".join(repr(a) for a in aliases_of(target)) or "none"
    handle = handle_label(target, schema)
    held = f"{title}; aliases: {aliases}" + (f"; handle: {handle!r}" if handle else "")
    other = f"; {label!r} names {', '.join(elsewhere[:3])}" if elsewhere else ""
    reason = (
        f"{where}: [[{ref}|{label}]] — {label!r} is none of {ref}'s names ({held}){other}. A label names the target, "
        f"not its kind, status or source: it is one of its names, or shares a word with one (a model code counts inside a longer code, "
        f"GQ800A in 65GQ800A). Use one of its names, or add {label!r} to {ref}'s aliases if that is what it is called"
    )
    return [Finding("link_label_mismatch", reason, field=where, facts={"target": ref, "label": label, "names": known})]


def stranded_labels(
    target: Entity, dropped: Collection[str], sources: Iterable[Entity], schemas: Mapping[str, EntityType]
) -> list[Finding]:
    """``link_label_mismatch`` findings for the links in ``sources`` that are labelled with an alias ``target`` is
    dropping: after the write each would be a label the target no longer answers to (a2kay-6x01.29). ``target`` is
    the entity as it will be, ``dropped`` the aliases it loses."""
    ref = short_ref(target)
    gone = {resolution_key(a) for a in dropped}
    schema = schemas.get(target.type)
    keys = name_keys(target, schema)
    out: list[Finding] = []
    for source in sources:
        if short_ref(source) == ref:
            continue
        for anchor, label, where in anchored_links(source, schemas.get(source.type)):
            if anchor != ref or resolution_key(label) not in gone or resolution_key(label) in keys:
                continue
            if shares_a_name_word(label, (*names_of(target, schema), target.id)):
                continue
            reason = (
                f"{short_ref(source)} {where}: [[{ref}|{label}]] is labelled with {label!r}, an alias this update removes from {ref}. "
                f"Relabel that link with one of {ref}'s names, or keep {label!r} in its aliases"
            )
            facts = {"target": ref, "label": label, "used_by": short_ref(source), "in": where}
            out.append(Finding("link_label_mismatch", reason, field="aliases", facts=facts))
    return out


# --- what a write adds, against the index ----------------------------------------------


def twin_findings(kind: str, title: str, twins: Sequence[str], mine: str | None = None) -> list[Finding]:
    """``duplicate_entity`` for a create titled like ``twins``: entities of the kind under the same parent."""
    others = [t for t in twins if t != mine]
    if not others:
        return []
    reason = (
        f"title: another {kind} titled {title!r} already sits here ({', '.join(others[:5])}); "
        "if it is the same thing, update it — `find` before creating"
    )
    return [Finding("duplicate_entity", reason, field="title", facts={"existing": others[:5]})]


def alias_clashes(added: Mapping[str, Collection[str]], scope: str) -> list[Finding]:
    """``duplicate_alias`` for each alias or handle a write adds that another entity in ``scope`` already
    answers to (ADR 0050): a link by that name from inside the scope would be ambiguous. ``added`` maps
    each new name to the other anchors holding it there."""
    out: list[Finding] = []
    where = scope or "the vault root"
    for name, holders in added.items():
        if not holders:
            continue
        refs = ", ".join(sorted(holders)[:5])
        reason = f"aliases: {name!r} already names {refs} in {where}; an alias is unique in its scope — pick another, or link that one"
        out.append(Finding("duplicate_alias", reason, field="aliases", facts={"name": name, "existing": sorted(holders)[:5]}))
    return out


def intended_shadows(value: object) -> frozenset[str]:
    """The names an entity says it hides on purpose (its ``shadows`` field), folded as a link resolves them."""
    items: Iterable[object] = cast("Iterable[object]", value) if isinstance(value, (list, tuple, set, frozenset)) else [value]
    return frozenset(resolution_key(i).casefold() for i in items if isinstance(i, str) and i.strip())


def shadow_clashes(added: Mapping[str, Collection[str]], scope: str, intended: Collection[str]) -> list[Finding]:
    """``shadowed_name`` for each alias or handle a write adds that an entity in a scope around ``scope``
    also answers to (ADR 0050, 0072): from inside ``scope`` the name would stop meaning that one. The
    writer who means it names the name in ``shadows``. ``added`` maps each new name to the outer anchors
    holding it; ``intended`` is the folded ``shadows`` set."""
    out: list[Finding] = []
    where = scope or "the vault root"
    for name, hidden in added.items():
        if not hidden or resolution_key(name).casefold() in intended:
            continue
        refs = ", ".join(sorted(hidden)[:5])
        reason = (
            f"aliases: {name!r} would hide {refs}, which answers to it outside {where}; "
            f"pick another name, or if hiding it is intended add {name!r} to shadows"
        )
        out.append(Finding("shadowed_name", reason, field="aliases", facts={"name": name, "hides": sorted(hidden)[:5]}))
    return out
