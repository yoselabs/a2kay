"""The content lift: facts K was navigated by, out of ``extra`` into declared homes (content-homes D4).

July's migration kept every key a kind did not declare in ``extra.k_frontmatter``, where
nothing is an edge or a property, and filled titles from slugs and ``created`` from its own
clock. This plans the repair, one in-memory pass over the vault's files, the K tree and the
K git log; it writes nothing. Six steps, in the order they are applied:

- ``aliases`` — K codes (``R189``, ``P160``, ``R189#C9``), K's own aliases, K folder names.
- ``dates`` — ``created``, the earlier of the K first-add commit and K's own date; empty
  declared domain dates filled.
- ``attendees`` — a call's K participants, projects and companies as links.
- ``titles`` — K names and headings in place of slug and file-stem titles.
- ``duplicates`` — groups with a proposed survivor; report only, a person picks.
- ``links`` — prose links to K ``.md`` paths rewritten as anchored links.
- ``bodies`` — a July summary followed by the full K text (the 2026-10-03 fill appended it):
  the K text stays, and what only the summary says moves after it.

A :class:`Change` names an entity by ``type/id`` and carries only what that step sets, so
an applied step never touches another step's fields.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from any_markdown import Markdown, anchor_of
from lean_wire import is_empty

from a2kay.core.link import Link
from a2kay.core.time_interval import format_interval, interval
from a2kay.core.uri import resolution_key
from a2kay.services.content_checks import duplicate_groups, normalized_title, path_links, short_ref
from a2kay.services.files.walk import iter_stored, read_document

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.services.migration.k_history import KHistory

STEPS = ("aliases", "dates", "attendees", "titles", "duplicates", "links", "bodies")

#: How many changes a step's report shows.
SAMPLE = 10
_DAY = timedelta(days=1)

#: Kinds whose K folder number is a code, and the code's letter.
_CODED = {"research": "R", "project": "P"}
_FOLDER_NUMBER = re.compile(r"^(\d+)[a-z]?-")
_CODE_ID = re.compile(r"^[A-Za-z]?(\d+)$")
#: A self-typed corpus's id: a short capital prefix and a number (``S257``, ``H020``, ``T3``).
_TYPED_ID = re.compile(r"^[A-Z]{1,3}\d+[a-z]?$")
#: A source's numbering in front of a name: ``R165: ``, ``P160 — ``, ``170: ``.
_NUMBERED = re.compile(r"^[RPrp]?\d+[a-z]?\s*[:\u2014\u2013-]\s*")
_H1 = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.MULTILINE)
_H1_OR_H2 = re.compile(r"^#{1,2}\s+(.+?)\s*#*\s*$", re.MULTILINE)
#: Any heading line, its level kept: a summary's section moved under ``FROM_SUMMARY`` goes one deeper.
_ANY_HEADING = re.compile(r"^#{1,6}\s+.+$", re.MULTILINE)
_DATE_LINE = re.compile(r"^\W*Date\W*\s*(\d{4}-\d{2}-\d{2})", re.MULTILINE | re.IGNORECASE)
_TRAILING_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})$")
_LEADING_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
#: A call title the migration made from the file stem (``03 15_10 00 00Z``).
_STEM_TITLE = re.compile(r"^[\d _:.\-]+Z?(\.\w+)?( \w+)?$")
#: Journal sections every day has; a heading that names the day is any other one.
_TEMPLATE_SECTIONS = frozenset({"plan", "done", "notes", "links", "log", "todo", "tasks"})

#: Domain dates per kind: the declared field, and the ``k_frontmatter`` keys that fill it.
_DOMAIN_DATES: dict[str, tuple[str, tuple[str, ...]]] = {
    "decision": ("date", ("decided", "date", "created")),
    "signal": ("date", ("observed", "date_observed", "date")),
    "capture": ("arrived_at", ("created", "date")),
    "call": ("recorded_at", ("recorded_at", "date")),
}

#: Call attendee keys in K, and the link field and kind each fills.
_ATTENDEES: tuple[tuple[str, str, str], ...] = (
    ("participants", "people", "person"),
    ("people", "people", "person"),
    ("projects", "projects", "project"),
    ("project", "projects", "project"),
    ("companies", "companies", "company"),
)


@dataclass(frozen=True)
class Change:
    """What one step sets on one entity: fields, the body, ``created``."""

    ref: str
    set: dict[str, Any] = field(default_factory=dict)
    body: str | None = None
    created: datetime | None = None

    @property
    def names(self) -> list[str]:
        """The field names it changes — what a report may show."""
        return [*self.set, *(["body"] if self.body is not None else []), *(["created"] if self.created is not None else [])]


@dataclass
class Step:
    """One step's proposal: its changes, named counts, and refs a person should look at."""

    name: str
    changes: list[Change] = field(default_factory=list)
    counts: Counter[str] = field(default_factory=Counter)
    review: dict[str, list[str]] = field(default_factory=dict)

    def note(self, section: str, line: str) -> None:
        self.review.setdefault(section, []).append(line)


@dataclass
class LiftPlan:
    steps: dict[str, Step]
    #: Why an applied step would be refused, per step.
    blocked: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Held:
    entity: Entity
    rel: str

    @property
    def ref(self) -> str:
        return short_ref(self.entity)

    @property
    def extra(self) -> dict[str, Any]:
        extra = self.entity.fields.get("extra")
        return cast("dict[str, Any]", extra) if isinstance(extra, dict) else {}

    @property
    def kf(self) -> dict[str, Any]:
        kf = self.extra.get("k_frontmatter")
        return cast("dict[str, Any]", kf) if isinstance(kf, dict) else {}

    @property
    def k_source(self) -> str | None:
        source = self.extra.get("k_source")
        return None if is_empty(source) else str(source).split("#", 1)[0].strip("/")


class _World:
    """Everything every step reads, read once."""

    def __init__(
        self,
        vault: Path,
        schemas: Mapping[str, EntityType],
        source: Path,
        history: KHistory | None,
        born: Callable[[Path], datetime | None] | None = None,
    ) -> None:
        self.schemas = schemas
        self.source = source
        self.history = history
        self.born = born or _birth_time
        self._k_frontmatter: dict[str, dict[str, Any]] = {}
        self.held = [_Held(s.entity, s.rel) for s in iter_stored(vault, schemas)]
        self.by_ref = {h.ref: h for h in self.held}
        self.keys: dict[str, set[str]] = {}
        for h in self.held:
            for key in _keys_of(h.entity):
                self.keys.setdefault(key, set()).add(h.ref)
        self.by_source: dict[str, list[str]] = {}
        for h in self.held:
            if h.k_source is not None:
                self.by_source.setdefault(h.k_source, []).append(h.ref)

    def learn(self, changes: Iterable[Change]) -> None:
        """Add the aliases ``changes`` give to the names entities answer to."""
        for change in changes:
            for alias in _strings(change.set.get("aliases")):
                self.keys.setdefault(resolution_key(alias), set()).add(change.ref)

    def k_frontmatter(self, h: _Held) -> dict[str, Any]:
        """The frontmatter of the K file ``h`` came from, read from that file (cached).

        Not ``extra.k_frontmatter``: the July migration moved a parseable ``created`` out of
        it into the entity's own ``created``, so a date read only from ``extra`` is missing
        exactly where the K file had one."""
        path = _k_path(self, h)
        if path is None:
            return {}
        key = str(path)
        if key not in self._k_frontmatter:
            doc = read_document(self.source, str(path.relative_to(self.source)))
            self._k_frontmatter[key] = dict(doc.frontmatter) if doc is not None else {}
        return self._k_frontmatter[key]

    def k_value(self, h: _Held, key: str) -> object:
        """``key`` as the K file says it, else as ``extra.k_frontmatter`` kept it."""
        value = self.k_frontmatter(h).get(key)
        return h.kf.get(key) if is_empty(value) else value

    def of_kind(self, kind: str) -> Iterable[_Held]:
        return (h for h in self.held if h.entity.type == kind)

    def find(self, name: str, kind: str) -> list[str]:
        """The entities of ``kind`` that answer to ``name`` exactly (title, alias, id)."""
        key = resolution_key(anchor_of(name))
        return sorted(r for r in self.keys.get(key, ()) if r.split("/", 1)[0] == kind)


def _birth_time(path: Path) -> datetime | None:
    """When ``path`` was created on this disk, where the file system records it (macOS)."""
    try:
        born = getattr(path.stat(), "st_birthtime", None)
    except OSError:
        return None
    return None if born is None else datetime.fromtimestamp(born, UTC)


def _k_path(world: _World, h: _Held) -> Path | None:
    """The K file ``h`` came from; a folder means its readme."""
    if not h.k_source:
        return None
    path = world.source / h.k_source
    if path.is_dir():
        path = next((path / n for n in ("readme.md", "README.md") if (path / n).is_file()), path)
    return path if path.is_file() else None


def _keys_of(entity: Entity) -> set[str]:
    aliases = entity.fields.get("aliases")
    names: list[object] = [entity.title, entity.id, short_ref(entity), entity.fields.get("legal_name")]
    names += cast("list[object]", aliases) if isinstance(aliases, list) else []
    return {resolution_key(n) for n in names if isinstance(n, str) and n.strip()}


def _strings(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in cast("list[object]", value) if not is_empty(v)]
    return [] if is_empty(value) else [str(value)]


def _date_text(value: object) -> str | None:
    """``value`` written as the date (or instant) it names, or ``None`` when it names none."""
    span = interval(value)
    return None if span is None else format_interval(*span)


def _as_utc(value: object) -> datetime | None:
    span = interval(value)
    return None if span is None else span[0].replace(tzinfo=UTC)


# --- (a) aliases ----------------------------------------------------------------------


def _code_number(h: _Held) -> int | None:
    match = _CODE_ID.match(str(h.kf.get("id", "")).strip())
    if match:
        return int(match.group(1))
    folder = (h.k_source or "").split("/")
    match = _FOLDER_NUMBER.match(folder[1]) if len(folder) == 2 else None
    return int(match.group(1)) if match else None


def _folder_name(h: _Held) -> str | None:
    """The K folder a container came from, when its ``k_source`` names a folder."""
    parts = (h.k_source or "").split("/")
    return parts[1] if len(parts) == 2 and "." not in parts[1] else None


def _proposed_aliases(h: _Held, world: _World) -> list[tuple[str, str]]:
    """``(alias, what it is)`` in the order they are added: codes, K's own, the folder."""
    out: list[tuple[str, str]] = []
    letter = _CODED.get(h.entity.type)
    number = _code_number(h) if letter else None
    if letter and number is not None:
        out += [(f"{letter}{number}", "code"), (f"{letter}{number:03d}", "code")]
    owner = _coded_ancestor(h, world)
    claim = h.extra.get("k_claim")
    claim_id = cast("dict[str, Any]", claim).get("id") if isinstance(claim, dict) else None
    if not is_empty(claim_id) and owner is not None:
        out.append((f"{owner}#{claim_id}", "code"))
    typed = str(h.kf.get("id", "")).strip()
    if not letter and _TYPED_ID.match(typed):
        # A self-typed corpus's own id (S257, H020): bodies cite it bare, so the bare form
        # is an alias where it is unique; the owner-prefixed one is unique by construction.
        out += [(f"{owner}:{typed}", "code")] if owner is not None else []
        out.append((typed, "code"))
    out += [(alias, "K alias") for alias in _strings(h.kf.get("aliases"))]
    folder = _folder_name(h)
    if folder is not None:
        out.append((folder, "folder name"))
    seen: set[str] = set()
    unique = []
    for alias, what in out:
        if alias not in seen:
            seen.add(alias)
            unique.append((alias, what))
    return unique


def _coded_ancestor(h: _Held, world: _World) -> str | None:
    """The code (``R42``, ``P160``) of the nearest research or project above ``h``."""
    parent = h.entity.parent
    while parent is not None:
        held = world.by_ref.get(f"{parent.type}/{parent.id}")
        if held is None:
            return None
        number = _code_number(held) if held.entity.type in _CODED else None
        if number is not None:
            return f"{_CODED[held.entity.type]}{number}"
        parent = held.entity.parent
    return None


def _aliases(world: _World) -> Step:
    step = Step("aliases")
    wanted: dict[str, list[tuple[str, str]]] = {}
    claimants: dict[str, set[str]] = {}
    for h in world.held:
        own = _keys_of(h.entity)
        fresh = [(a, w) for a, w in _proposed_aliases(h, world) if resolution_key(a) not in own]
        if fresh:
            wanted[h.ref] = fresh
            for alias, _ in fresh:
                claimants.setdefault(resolution_key(alias), set()).add(h.ref)
    reported: set[tuple[str, str]] = set()
    for ref, fresh in wanted.items():
        keep: list[str] = []
        for alias, what in fresh:
            key = resolution_key(alias)
            others = (world.keys.get(key, set()) | claimants[key]) - {ref}
            if others:
                step.counts["collisions"] += 1
                label = alias if what == "code" else what
                line = f"{label}: {', '.join(sorted({ref, *others}, key=_ref_order))}"
                if (label, line) not in reported:
                    reported.add((label, line))
                    step.note("collisions", line)
                continue
            keep.append(alias)
            step.counts[f"aliases_{what.replace(' ', '_')}"] += 1
        if keep:
            current = _strings(world.by_ref[ref].entity.fields.get("aliases"))
            step.changes.append(Change(ref, set={"aliases": [*current, *keep]}))
    return step


def _ref_order(ref: str) -> tuple[str, int, str]:
    kind, _, id_ = ref.partition("/")
    return (kind, int(id_), "") if id_.isdigit() else (kind, 1 << 62, id_)


# --- (b) dates ------------------------------------------------------------------------


def _dates(world: _World) -> Step:
    step = Step("dates")
    for h in world.held:
        created = _created(h, world, step)
        fields: dict[str, Any] = {}
        schema = world.schemas.get(h.entity.type)
        declared = {f.name for f in schema.fields} if schema is not None else set()
        target, keys = _DOMAIN_DATES.get(h.entity.type, ("", ()))
        if h.entity.type == "journal":
            target = "date"
        if target and target in declared and is_empty(h.entity.fields.get(target)):
            value, rule = _domain_date(h, world, keys)
            if value is not None:
                fields[target] = value
                step.counts[f"{h.entity.type}.{target}_from_{rule}"] += 1
            else:
                step.counts[f"{h.entity.type}.{target}_not_found"] += 1
        elif h.entity.type == "capture" and (earlier := _arrival_before_floor(h, world)) is not None:
            fields["arrived_at"] = earlier
            step.counts["capture.arrived_at_floor_replaced"] += 1
        if created is not None or fields:
            step.changes.append(Change(h.ref, set=fields, created=created))
    return step


def _created(h: _Held, world: _World, step: Step) -> datetime | None:
    """The ``created`` to write: K's date when it moves the current one by more than a day,
    and never later than ``updated`` (a K cutoff stamped some entities after their last edit)."""
    meta = h.entity.meta
    current = meta.created if meta is not None else None
    updated = meta.updated if meta is not None else None
    candidate = _k_created(h, world, step)
    if candidate is not None and current is not None and abs(current - candidate[0]) <= _DAY:
        candidate = None
    value = candidate[0] if candidate is not None else current
    if value is not None and updated is not None and value > updated:
        step.counts["created_clamped_to_updated"] += 1
        return updated
    if candidate is None:
        return None
    step.counts["created_from_git" if candidate[1] else "created_from_frontmatter"] += 1
    return candidate[0]


def _k_created(h: _Held, world: _World, step: Step) -> tuple[datetime, bool] | None:
    """K's ``created`` and whether it came from git: the earlier of the K add commit and the
    K file's frontmatter. A file is committed no earlier than it is written, so the commit is
    an upper bound, and K's root commit and later bulk imports are floors, not births."""
    git = world.history.added(h.k_source) if world.history is not None and h.k_source else None
    written = _as_utc(world.k_value(h, "created"))
    if git is not None and written is not None and abs(git - written) > _DAY:
        step.counts["created_git_vs_frontmatter_over_a_day"] += 1
    from_git = git is not None and (written is None or git <= written + _DAY)
    chosen = git if from_git else written
    if chosen is None:
        return None
    if from_git and world.history is not None and git == world.history.root:
        step.counts["created_at_k_root_commit"] += 1
    return chosen, from_git


def _arrival_before_floor(h: _Held, world: _World) -> str | None:
    """An earlier K date for a capture whose ``arrived_at`` is its K add commit's day.

    Undoes the first dates pass, which filled ``arrived_at`` from the add commit when the
    K ``created`` it could not see was earlier; a bulk commit's day is a floor."""
    if world.history is None or not h.k_source:
        return None
    added = world.history.added(h.k_source)
    current = _as_utc(h.entity.fields.get("arrived_at"))
    if added is None or current is None or current.date() != added.date():
        return None
    for key in ("created", "date"):
        written = _as_utc(world.k_value(h, key))
        if written is not None and written < current - _DAY:
            return _date_text(world.k_value(h, key))
    return None


def _domain_date(h: _Held, world: _World, keys: Sequence[str]) -> tuple[str | None, str]:
    if h.entity.type == "journal":
        match = _TRAILING_DATE.search(h.entity.id)
        return (match.group(1), "id") if match else (None, "")
    for key in keys:
        value = _date_text(world.k_value(h, key))
        if value is not None:
            return value, key
    if h.entity.type == "call":
        # The date only: ids mix `Z` and bare times, so no zone is guessed.
        match = _LEADING_DATE.match(h.entity.id)
        return (match.group(1), "id") if match and _date_text(match.group(1)) else (None, "")
    if h.entity.type == "decision":
        match = _DATE_LINE.search(h.entity.body)
        if match and _date_text(match.group(1)):
            return match.group(1), "body"
    if h.entity.type == "capture":
        return _k_arrival(h, world)
    return None, ""


def _k_arrival(h: _Held, world: _World) -> tuple[str | None, str]:
    """A capture's arrival from K's history: the add commit, else the file's birth on disk."""
    if world.history is None or not h.k_source:
        return None, ""
    added = world.history.added(h.k_source)
    if added is not None:
        return added.strftime("%Y-%m-%d"), "k_git"
    # No history: an ignored K file (`Untitled 15.md`). Its birth on disk is the arrival;
    # a file with history never reaches here, so a mass copy's birth day is never used.
    path = _k_path(world, h)
    born = world.born(path) if path is not None else None
    return (born.strftime("%Y-%m-%d"), "k_birth") if born is not None else (None, "")


# --- (c) attendees --------------------------------------------------------------------


def _link(world: _World, ref: str) -> str:
    title = world.by_ref[ref].entity.title or ""
    return f"[[{ref}|{title}]]" if title else f"[[{ref}]]"


def _current_refs(value: object) -> list[str]:
    items: list[object] = cast("list[object]", value) if isinstance(value, list) else []
    return [f"{item.ref.type}/{item.ref.id}" for item in items if isinstance(item, Link) and item.ref is not None]


#: Below this, an enricher's match of a name to a K entity is not taken (it is counted).
MIN_CONFIDENCE = 0.5


def _attendee(world: _World, item: object, kind: str) -> tuple[str, str | None]:
    """How one K attendee entry resolves: ``(outcome, ref)``.

    K wrote three shapes: a bare name (``project: "[[Acme]]"``), a transcript participant
    ``{email, name, present}``, and an enricher's match ``{name, slug, confidence}`` whose
    ``slug`` is the K folder name — an alias once the aliases step has run. A participant
    marked not present, or a match below :data:`MIN_CONFIDENCE`, is skipped and counted.
    """
    if isinstance(item, dict):
        entry = cast("dict[str, Any]", item)
        names = [str(entry[k]) for k in ("slug", "name", "email") if not is_empty(entry.get(k))]
        confidence = entry.get("confidence")
        if isinstance(confidence, int | float) and not isinstance(confidence, bool) and confidence < MIN_CONFIDENCE:
            return "low_confidence", None
    else:
        names = _strings(item)
    hits: list[str] = []
    for name in names:
        hits = world.find(name, kind)
        if len(hits) == 1:
            break
    if isinstance(item, dict) and cast("dict[str, Any]", item).get("present") is False:
        return ("absent_would_match" if len(hits) == 1 else "absent"), None
    if len(hits) == 1:
        return "matched", hits[0]
    if not names:
        return "empty", None
    return ("ambiguous" if hits else "unmatched"), None


def _attendees(world: _World) -> Step:
    step = Step("attendees")
    for h in world.of_kind("call"):
        found: dict[str, list[str]] = {}
        outcomes: Counter[str] = Counter()
        for key, target, kind in _ATTENDEES:
            raw = h.kf.get(key)
            for item in cast("list[object]", raw) if isinstance(raw, list) else [raw]:
                outcome, ref = _attendee(world, item, kind)
                outcomes[outcome] += 1
                if ref is not None and ref not in found.setdefault(target, []):
                    found[target].append(ref)
        outcomes.pop("empty", None)
        step.counts.update({f"names_{k}": v for k, v in outcomes.items()})
        for outcome in ("unmatched", "ambiguous"):
            if outcomes[outcome]:
                step.note(f"calls_with_{outcome}_names", h.ref)
        fields: dict[str, Any] = {}
        for target, refs in found.items():
            current = h.entity.fields.get(target)
            have = _current_refs(current)
            new = [r for r in refs if r not in have]
            if new:
                fields[target] = [*_kept(world, current, new), *(_link(world, r) for r in new)]
        if fields:
            step.changes.append(Change(h.ref, set=fields))
    return step


def _kept(world: _World, current: object, new: Sequence[str]) -> list[str]:
    """The values a call already holds, as stored, less the names the new links replace."""
    out: list[str] = []
    for item in cast("list[object]", current) if isinstance(current, list) else []:
        if isinstance(item, Link) and item.ref is not None:
            out.append(_link(world, f"{item.ref.type}/{item.ref.id}") if f"{item.ref.type}/{item.ref.id}" in world.by_ref else item.stored)
            continue
        text = item.text if isinstance(item, Link) else str(item)
        kind = new[0].split("/", 1)[0]
        if not set(world.find(text, kind)) & set(new):
            out.append(item.stored if isinstance(item, Link) else text)
    return out


def attendee_fields_are_links(schemas: Mapping[str, EntityType]) -> str | None:
    """Why the attendees step may not be applied to a vault with these schemas, or ``None``."""
    call = schemas.get("call")
    if call is None:
        return "the vault has no call kind"
    wrong = [f.name for f in call.fields if f.name in {"people", "projects", "companies"} and f.link_target is None]
    if wrong:
        return f"the vault's call declares {', '.join(sorted(wrong))} as text, not links: run `a2kay ontology update` first"
    return None


# --- (d) titles -----------------------------------------------------------------------


def _slug_words(text: str) -> str:
    return normalized_title(_FOLDER_NUMBER.sub("", text).replace("-", " ").replace("_", " "))


def _derived(h: _Held) -> bool:
    """Whether the current title is the migration's guess from a slug or file stem."""
    title = normalized_title(h.entity.title)
    if not title:
        return True
    stems = {h.entity.id, h.rel.rsplit("/", 1)[-1].rsplit(".", 1)[0], *h.rel.split("/")[1:2]}
    folder = _folder_name(h)
    if folder is not None:
        stems.add(folder)
    if h.k_source:
        stems.add(h.k_source.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    return title in {_slug_words(s) for s in stems} or title == normalized_title(h.entity.id)


def _named(h: _Held) -> str | None:
    for key in ("name", "title"):
        value = h.kf.get(key)
        if isinstance(value, str) and value.strip() and "{" not in value:
            return _NUMBERED.sub("", value.strip())
    heading = _H1.search(h.entity.body)
    return _NUMBERED.sub("", heading.group(1)) if heading else None


def _call_title(h: _Held, world: _World, attendees: Mapping[str, Change]) -> str | None:
    when = interval(h.entity.fields.get("recorded_at"))
    if when is None:
        return None
    title = f"Call {when[0]:%Y-%m-%d %H:%M}"
    proposed = attendees.get(h.ref)
    refs = {
        target: _current_refs(h.entity.fields.get(target))
        + [anchor_of(v).split("|", 1)[0] for v in (proposed.set.get(target, []) if proposed else [])]
        for target in ("projects", "people")
    }
    projects = [r for r in dict.fromkeys(refs["projects"]) if r in world.by_ref]
    people = [r for r in dict.fromkeys(refs["people"]) if r in world.by_ref]
    names = [world.by_ref[projects[0]].entity.title] if projects else [world.by_ref[p].entity.title for p in people[:2]]
    names = [n for n in names if n]
    return f"{title} · {', '.join(names)}" if names else title


def _journal_title(h: _Held) -> str | None:
    match = _TRAILING_DATE.search(h.entity.id)
    if match is None:
        return None
    for heading in _H1_OR_H2.finditer(h.entity.body):
        text = str(heading.group(1)).strip()
        if text.casefold() not in _TEMPLATE_SECTIONS and text != match.group(1):
            return f"{match.group(1)} — {text}"
    return match.group(1)


def _titles(world: _World, attendees: Mapping[str, Change]) -> Step:
    step = Step("titles")
    for h in world.held:
        kind = h.entity.type
        if kind == "call":
            if not _STEM_TITLE.match(h.entity.title or ""):
                continue
            proposed, rule = _call_title(h, world, attendees), "call_time"
        elif not _derived(h):
            continue
        elif kind in _CODED:
            proposed, rule = _named(h), "k_name_or_h1"
        elif kind == "journal":
            proposed, rule = _journal_title(h), "journal_date"
        elif not (h.entity.title or "").strip():
            heading = _H1.search(h.entity.body)
            proposed, rule = (heading.group(1) if heading else None), "h1"
        else:
            continue
        if proposed and normalized_title(proposed) != normalized_title(h.entity.title):
            step.changes.append(Change(h.ref, set={"title": proposed}))
            step.counts[f"{kind}_{rule}"] += 1
        else:
            step.counts[f"{kind}_left_derived"] += 1
    return step


# --- (e) duplicates -------------------------------------------------------------------


def _backlinks(world: _World) -> Counter[str]:
    """Inbound links per entity, from bodies and link fields, by exact resolution."""
    counts: Counter[str] = Counter()
    for h in world.held:
        targets: set[str] = set()
        for link in Markdown(h.entity.body).wikilinks:
            hits = world.keys.get(resolution_key(link.anchor), set())
            if len(hits) == 1:
                targets |= hits
        for value in h.entity.fields.values():
            for item in cast("list[object]", value) if isinstance(value, list) else [value]:
                if isinstance(item, Link):
                    hits = world.keys.get(resolution_key(item.anchor), set())
                    if len(hits) == 1:
                        targets |= hits
        for target in targets - {h.ref}:
            counts[target] += 1
    return counts


def _older(world: _World, ref: str) -> tuple[int, datetime, str]:
    _, _, id_ = ref.partition("/")
    meta = world.by_ref[ref].entity.meta
    created = meta.created if meta is not None and meta.created is not None else datetime.max.replace(tzinfo=UTC)
    return (int(id_) if id_.isdigit() else 1 << 62, created, ref)


def _duplicates(world: _World) -> Step:
    step = Step("duplicates")
    groups: list[tuple[str, list[str]]] = [
        (how, [short_ref(e) for e in members]) for how, members in duplicate_groups([h.entity for h in world.held])
    ]
    seen = {frozenset(refs) for _, refs in groups}
    by_source_title: dict[tuple[str, str, str], list[str]] = {}
    for h in world.held:
        if h.k_source:
            by_source_title.setdefault((h.entity.type, h.k_source, normalized_title(h.entity.title)), []).append(h.ref)
    for refs in by_source_title.values():
        if len(refs) > 1 and frozenset(refs) not in seen:
            groups.append(("same K source and title", refs))
            seen.add(frozenset(refs))
    calls = {h.entity.id: h.ref for h in world.of_kind("call")}
    for id_, ref in calls.items():
        for suffix in ("_transcript", ".accu"):
            twin = calls.get(f"{id_}{suffix}")
            if twin is not None and frozenset((ref, twin)) not in seen:
                groups.append(("call stem twin", [ref, twin]))
                seen.add(frozenset((ref, twin)))
    backlinks = _backlinks(world)
    for how, refs in groups:
        ranked = sorted(refs, key=lambda r: (-backlinks[r], _older(world, r)))
        survivor, losers = ranked[0], ranked[1:]
        parts = ", ".join(f"{r} ({backlinks[r]} backlinks)" for r in losers)
        step.note("groups", f"survivor {survivor} ({backlinks[survivor]} backlinks) · merge {parts}: {how}")
        step.counts[how.replace(" ", "_")] += 1
        if backlinks[survivor] == backlinks[ranked[1]]:
            step.counts["survivor_by_tie_break"] += 1
    return step


# --- (f) links ------------------------------------------------------------------------


def _resolve_k_path(world: _World, h: _Held, target: str) -> list[str]:
    base = h.k_source or ""
    folder = base if _folder_name(h) is not None or (world.source / base).is_dir() else posixpath.dirname(base)
    path = target.split("#", 1)[0]
    candidates = [posixpath.normpath(posixpath.join(folder, path)), posixpath.normpath(path.lstrip("/"))]
    for candidate in candidates:
        for key in (candidate, posixpath.dirname(candidate) if candidate.rsplit("/", 1)[-1].lower() == "readme.md" else None):
            if key and key in world.by_source:
                return world.by_source[key]
    return []


def _links(world: _World) -> Step:
    step = Step("links")
    for h in world.held:
        found = path_links(h.entity.body)
        if not found or not h.k_source:
            step.counts["links_unresolved"] += len(found)
            continue
        body = h.entity.body
        rewritten = 0
        for link in reversed(found):
            hits = _resolve_k_path(world, h, link.target)
            if len(hits) != 1:
                step.counts["links_ambiguous" if hits else "links_unresolved"] += 1
                continue
            label = link.label.strip() or world.by_ref[hits[0]].entity.title or ""
            anchored = f"[[{hits[0]}|{label}]]" if label else f"[[{hits[0]}]]"
            start, end = link.span
            body = body[:start] + anchored + body[end:]
            rewritten += 1
        if rewritten:
            step.counts["links_anchored"] += rewritten
            step.changes.append(Change(h.ref, body=body))
    return step


# --- (g) bodies -----------------------------------------------------------------------

_HEADER_KEY = re.compile(r"^[A-Za-z_][\w-]*:(\s|$)")
_HEADER_LINE = re.compile(r"^([A-Za-z_][\w-]*:(\s|$)|\s+\S|-\s)")
#: A summary section is covered when this share of its words occur in the K text.
COVERED = 0.75
#: The heading the summary's own parts move under, after the K text.
FROM_SUMMARY = "## From the July summary"
_WORD = re.compile(r"[^\W\d_]{3,}|\d{3,}")
_COMMON = frozenset(["the", "and", "for", "with", "are", "was", "not", "but", "this", "that", "from", "into", "its", "has", "have"])


def _k_body(world: _World, h: _Held) -> str | None:
    """The K file's body (its frontmatter cut), for an entity whose ``k_source`` names one."""
    path = _k_path(world, h)
    if path is None:
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        text = text[end + 4 :] if end > 0 else text
    return text.strip()


def _yaml_header(text: str) -> bool:
    """Whether ``text`` is shaped like a frontmatter block (``---`` fences allowed): every line a ``key: value``, an
    indented continuation or a list item. By shape, not by parsing: a value such as
    ``fill the A: slots`` is no YAML, and the block is still a header."""
    lines = [ln for ln in text.splitlines() if ln.strip() and ln.strip() != "---"]
    return bool(lines) and _HEADER_KEY.match(lines[0]) is not None and all(_HEADER_LINE.match(ln) for ln in lines)


def _words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.casefold()) if w not in _COMMON]


def _pieces(text: str) -> list[tuple[str, str]]:
    """``(heading line, text)`` per section; the text before the first heading has none."""
    out: list[tuple[str, str]] = []
    last, head = 0, ""
    for m in _ANY_HEADING.finditer(text):
        out.append((head, text[last : m.start()]))
        head, last = m.group(0), m.end()
    out.append((head, text[last:]))
    return [(hd, body.strip()) for hd, body in out if body.strip() or hd]


def _bodies(world: _World) -> Step:
    """A body that is a summary and then the K text it summarised, as the K text and the
    summary's parts the K text does not cover. A part is covered when most of its words
    occur in the K text; a part that adds anything moves, whole, after it."""
    step = Step("bodies")
    for h in world.held:
        k = _k_body(world, h)
        first = k.split("\n", 1)[0].strip() if k else ""
        if not k or not _H1.fullmatch(first):
            continue
        body = h.entity.body
        at = body.find("\n" + first + "\n")
        if at <= 0 or not body[:at].strip():
            continue
        summary, kept_k = body[:at], body[at + 1 :].rstrip()
        if _yaml_header(summary):
            # K's own frontmatter left in the body by an earlier pass, not a summary.
            step.counts["bodies_skipped_yaml_header"] += 1
            continue
        vocabulary = set(_words(kept_k))
        linked = {link.anchor for link in Markdown(kept_k).wikilinks}
        moved: list[str] = []
        for heading, text in _pieces(summary):
            words = _words(text)
            covered = sum(1 for w in words if w in vocabulary) / len(words) if words else 1.0
            # A link is structure the words do not show: a part linking what the K text does not is kept.
            if covered >= COVERED and {link.anchor for link in Markdown(text).wikilinks} <= linked:
                continue
            moved.append(f"#{heading}\n\n{text}" if heading else text)
        new = kept_k + (f"\n\n{FROM_SUMMARY}\n\n" + "\n\n".join(moved) if moved else "") + "\n"
        step.changes.append(Change(h.ref, body=new))
        step.counts["bodies_summary_kept_in_part" if moved else "bodies_summary_dropped"] += 1
        step.counts["bodies_parts_moved"] += len(moved)
        if moved:
            step.note("summary_parts_moved", f"{h.ref}: {len(moved)}")
    return step


# --- the plan -------------------------------------------------------------------------


def plan(
    vault: Path,
    schemas: Mapping[str, EntityType],
    source: Path,
    history: KHistory | None,
    *,
    born: Callable[[Path], datetime | None] | None = None,
) -> LiftPlan:
    """Every step's proposal over ``vault``, read from files only; writes nothing.

    ``born`` says when a K file was created on disk (default: the file system's birth time)."""
    world = _World(vault, schemas, source, history, born)
    aliases = _aliases(world)
    # The later steps see the vault as the aliases step leaves it: a call naming a K
    # folder, or a body citing a code, resolves once the alias is there.
    world.learn(aliases.changes)
    attendees = _attendees(world)
    steps = {
        "aliases": aliases,
        "dates": _dates(world),
        "attendees": attendees,
        "titles": _titles(world, {c.ref: c for c in attendees.changes}),
        "duplicates": _duplicates(world),
        "links": _links(world),
        "bodies": _bodies(world),
    }
    if history is None:
        steps["dates"].note("notes", "the K source is no git repository: created comes from frontmatter only")
    blocked = {"duplicates": "duplicates are a report: a person picks each survivor"}
    reason = attendee_fields_are_links(schemas)
    if reason is not None:
        blocked["attendees"] = reason
    return LiftPlan(steps=steps, blocked=blocked)


def render(lift_plan: LiftPlan, *, applied: str | None = None) -> list[str]:
    """The report: per step, counts, a sample of changes as refs and field names, and the
    refs to review. Never a value: values carry names and body text."""
    lines = ["# Content lift", "", f"Mode: {'applied ' + applied if applied else 'dry run'}", ""]
    for name in STEPS:
        step = lift_plan.steps[name]
        lines += [f"## {name}", "", f"Changes: {len(step.changes)}"]
        if name in lift_plan.blocked:
            lines.append(f"Apply refused: {lift_plan.blocked[name]}")
        lines += ["", "### Counts", ""]
        lines += [f"- {key}: {value}" for key, value in sorted(step.counts.items())] or ["- none"]
        lines += ["", f"### Sample (first {SAMPLE})", ""]
        lines += [f"- {c.ref}: {', '.join(c.names)}" for c in step.changes[:SAMPLE]] or ["- none"]
        for section, refs in sorted(step.review.items()):
            lines += ["", f"### Review: {section} ({len(refs)})", "", *(f"- {r}" for r in refs)]
        lines.append("")
    return lines


__all__ = ["SAMPLE", "STEPS", "Change", "LiftPlan", "Step", "attendee_fields_are_links", "plan", "render"]
