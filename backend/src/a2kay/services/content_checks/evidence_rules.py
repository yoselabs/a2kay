"""The rules that judge a record's own evidence: a call's project tag, an observation's strength, a page's stage."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.calls.call_attribution import Known
from a2kay.core.calls.call_attribution import name_keys as call_name_keys
from a2kay.core.calls.call_evidence import Turn, parse_turns, score
from a2kay.services.content_checks.names import aliases_of, link_anchors, short_ref
from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.services.excerpts import NameIndex

#: An attribution row that is evidence by itself: the attribute-calls job found the target strongly, or the owner said so.
_BACKING_ROW = frozenset({"auto", "confirmed"})


def unbacked_project_findings(entity: Entity, names: NameIndex | None, held: Entity | None) -> list[Finding]:
    """``project_without_evidence``: a call names a project its own record never backs (a2kay-ba8o.35). Evidence is any
    of: the calendar title or the transcript names the project or a company it is ``about`` (``call_evidence.score``),
    a stakeholder of it is among the call's people or matched speakers, or an ``attributions`` row the job wrote
    strongly or the owner confirmed. The call's own title is no evidence: the bad tags rebuilt titles from the project's name.

    Judged only when a transcript of speaker turns can be read: a record not read is not a record without evidence, so a ``create``
    that attaches the transcript in the same call is judged by the doctor. A write is judged on the projects it adds."""
    stored = entity if entity.id else held  # a write's entity carries no id yet; the stored one names the record
    if names is None or stored is None or not stored.id:
        return []
    added = sorted(link_anchors(entity.fields.get("projects")) - (link_anchors(held.fields.get("projects")) if held is not None else set()))
    record = names.record_text(short_ref(stored)) if added else None
    turns: list[Turn] = parse_turns(record.text) if record is not None and record.text is not None else []
    if not turns:  # no transcript of speaker turns (a doc's projection is prose): nothing to judge the tag against
        return []
    present = link_anchors(entity.fields.get("people")) | {
        a for row in _rows(entity.fields.get("speakers")) for a in link_anchors(row.get("person"))
    }
    owned = {
        a for row in _rows(entity.fields.get("attributions")) if row.get("status") in _BACKING_ROW for a in link_anchors(row.get("target"))
    }
    event_title = entity.fields.get("event_title")
    out: list[Finding] = []
    for anchor in added:
        project = names.entity(anchor)
        if project is None or anchor in owned:
            continue
        known = Known(anchor, project.title or "", tuple(aliases_of(project)))
        if not call_name_keys(known):
            continue  # a name of generic words only (``Weekly sync``) cannot be judged from text
        stakeholders = {a for row in _rows(project.fields.get("stakeholders")) for a in link_anchors(row.get("person"))}
        if stakeholders & present:
            continue
        heard = event_title if isinstance(event_title, str) else None
        if any(score(name, event_title=heard, turns=turns).tier != "none" for name in (known, *_clients(project, names))):
            continue
        reason = (
            f"projects: {anchor} ({project.title}) has no evidence in this call: the calendar title and the transcript never "
            "name it or the client it is about, and none of its stakeholders took part; drop it, or link the project the call is about"
        )
        out.append(Finding("project_without_evidence", reason, field="projects", facts={"project": anchor}))
    return out


def _clients(project: Entity, names: NameIndex) -> list[Known]:
    """The companies ``project`` is ``about``, as names a call may say: a call names the client far more often than the
    project (``Zocdoc preparation`` for ``Zocdoc Infra TPM``)."""
    orgs = (names.entity(a) for a in sorted(link_anchors(project.fields.get("about"))) if a.startswith("org/"))
    return [Known(short_ref(org), org.title or "", tuple(aliases_of(org))) for org in orgs if org is not None]


def _rows(value: object) -> list[Mapping[str, object]]:
    items: list[object] = cast("list[object]", value) if isinstance(value, list) else []
    return [cast("Mapping[str, object]", i) for i in items if isinstance(i, dict)]


#: Strengths that claim more than someone's say-so; an observation resting on its own research's doc cannot back them.
_STRONG = frozenset({"documented", "measured"})


def circular_evidence(entity: Entity, names: NameIndex | None) -> list[Finding]:
    """``circular_evidence``: an observation at ``documented`` or ``measured`` whose only ``derived_from`` is a doc
    filed under the observation's own parent research. The doc is the same work in other words, so the strength
    is the author's, not the record's. A source, a conversation, or a doc elsewhere is outside work and does not trigger."""
    sources = link_anchors(entity.fields.get("derived_from"))
    if names is None or entity.type != "observation" or entity.parent is None or len(sources) != 1:
        return []
    if entity.fields.get("strength") not in _STRONG:
        return []
    (anchor,) = sources
    doc = names.entity(anchor)
    if doc is None or doc.type != "doc" or doc.parent is None or doc.parent.anchor != entity.parent.anchor:
        return []
    reason = (
        f"{anchor}: the only record, and it sits under the same research; strength {entity.fields['strength']} "
        "needs a record from outside it (a source, a conversation), or say `reported`"
    )
    return [Finding("circular_evidence", reason, field="derived_from", facts={"record": anchor})]


def stage_findings(entity: Entity, schema: EntityType, names: NameIndex | None) -> list[Finding]:
    """The stage rules (ADR 0083). ``stage_not_of_project``: the page's ``stage`` is a stage of a project the page
    is not in (its parent, or a project its ``projects`` names). ``outside_stage_range``: its date falls before the
    stage's ``starts_on`` or after its ``ends_on``; the range may be the wrong one, so it is advice."""
    anchors = link_anchors(entity.fields.get("stage"))
    if names is None or entity.type == "stage" or len(anchors) != 1:
        return []
    (anchor,) = anchors
    stage = names.entity(anchor)
    if stage is None or stage.type != "stage" or stage.parent is None:
        return []
    homes = {entity.parent.anchor} if entity.parent is not None else set()
    homes |= set(link_anchors(entity.fields.get("projects")))
    if stage.parent.anchor not in homes:
        reason = f"{anchor} belongs to {stage.parent.anchor}, which this {entity.type} is not in; name a stage of its own project"
        return [Finding("stage_not_of_project", reason, field="stage", facts={"stage": anchor, "project": stage.parent.anchor})]
    when = next((str(entity.fields[f])[:10] for f in schema.time_fields if entity.fields.get(f)), "")
    start, end = (str(stage.fields.get(f) or "")[:10] for f in ("starts_on", "ends_on"))
    if when and ((start and when < start) or (end and when > end)):
        reason = f"dated {when}, outside {anchor} ({start or '…'} to {end or '…'}); move it to the stage it belongs to or fix the range"
        return [Finding("outside_stage_range", reason, field="stage", facts={"stage": anchor, "date": when})]
    return []
