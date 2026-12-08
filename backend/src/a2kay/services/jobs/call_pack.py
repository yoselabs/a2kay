"""The context pack for reading one call (a2kay-ptj9.15): plain data the prompt builder embeds, no model call.

The extractor invents spellings without a closed list, and a relative date needs an anchor. The pack holds, for one
call: the projects the call is attributed to (with aliases), the people it involves with the projects each is a
stakeholder of, the resolved speakers (an unmatched label stays a label), and the call's date.

A person's projects are read from the projects, not the person: ``project.stakeholders`` cannot be queried from the
person side, so the stakeholders of every roster project are inverted here. A person with no project is a normal case:
an empty ``projects``. A call with no attributed project has an empty ``roster``, never an invented one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple, cast

from a2kay.services.jobs.call_candidates import paged

if TYPE_CHECKING:
    from a2kay.services.jobs.call_candidates import CandidateContext

ROSTER_TAG = "roster"


class ProjectEntry(NamedTuple):
    ref: str
    title: str
    aliases: tuple[str, ...]


class PersonEntry(NamedTuple):
    """``projects`` is empty for a person who stakes in no known project."""

    ref: str
    name: str
    projects: tuple[str, ...]


class SpeakerEntry(NamedTuple):
    """``person`` is None for a label nobody was matched to: it stays a label and is never written to a link."""

    label: str
    person: str | None


class CallPack(NamedTuple):
    """``date`` is the call's start day (YYYY-MM-DD), None when the call has no start."""

    date: str | None
    roster: tuple[ProjectEntry, ...]
    people: tuple[PersonEntry, ...]
    speakers: tuple[SpeakerEntry, ...]


def _items(value: object) -> list[object]:
    """The entries of a list-shaped field value; anything else holds none."""
    return list(value) if isinstance(value, (list, tuple)) else []


def _aliases(fields: dict[str, object]) -> tuple[str, ...]:
    raw = fields.get("aliases")
    return (raw,) if isinstance(raw, str) else tuple(str(a) for a in _items(raw))


def _ref(link: object) -> str | None:
    """A link as a read returns it: a ``{ref, title}`` object (a bare ref string is accepted too)."""
    if isinstance(link, dict):
        link = link.get("ref")
    return str(link) if link else None


def _refs(value: object) -> list[str]:
    if not value:
        return []
    items = [value] if isinstance(value, (str, dict)) else _items(value)
    return [ref for ref in map(_ref, items) if ref]


def _stakeholder_people(fields: dict[str, object]) -> list[str]:
    return [ref for row in _items(fields.get("stakeholders")) if isinstance(row, dict) and (ref := _ref(row.get("person")))]


def closed_roster(ctx: CandidateContext) -> list[ProjectEntry]:
    """Every project tagged ``roster``: the closed list a project name is chosen from."""
    rows = paged(ctx, type_="project", where={"tags": ROSTER_TAG}, fields=["aliases"])
    return [ProjectEntry(r.ref, r.title or r.ref.split("/", 1)[1], _aliases(dict(r.fields or {}))) for r in rows]


def _stakes(ctx: CandidateContext, projects: list[str]) -> dict[str, list[str]]:
    """Person ref → refs of the roster and attributed projects whose stakeholders name them."""
    refs = list(dict.fromkeys([*(e.ref for e in closed_roster(ctx)), *projects]))
    stakes: dict[str, list[str]] = {}
    for ref in refs:
        for person in _stakeholder_people(dict(ctx.read(ref=ref).fields)):
            stakes.setdefault(person, []).append(ref)
    return stakes


def read_pack(ctx: CandidateContext, call_ref: str) -> CallPack:
    """The pack for the conversation ``call_ref``."""
    held = ctx.read(ref=call_ref)
    fields = dict(held.fields)
    roster: list[ProjectEntry] = []
    for ref in _refs(fields.get("projects")):
        project = ctx.read(ref=ref)
        roster.append(ProjectEntry(ref, project.title or ref.split("/", 1)[1], _aliases(dict(project.fields))))
    rows = cast("list[dict[str, object]]", [r for r in _items(fields.get("speakers")) if isinstance(r, dict)])
    speakers = tuple(SpeakerEntry(str(row["label"]), _ref(row.get("person"))) for row in rows if row.get("label"))
    person_refs = list(dict.fromkeys([*_refs(fields.get("people")), *(s.person for s in speakers if s.person)]))
    stakes = _stakes(ctx, [p.ref for p in roster])
    people = tuple(PersonEntry(ref, ctx.read(ref=ref).title or ref.split("/", 1)[1], tuple(stakes.get(ref, ()))) for ref in person_refs)
    started = fields.get("started_at")
    return CallPack(str(started)[:10] if started else None, tuple(roster), people, speakers)
