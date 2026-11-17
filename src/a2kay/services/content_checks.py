"""Content rules — how an entity reads, beyond its fields fitting its kind (content-homes D3, ADR 0052).

A vault can satisfy every field rule and still read badly: a title that holds link markup, a body
that links a file path the graph cannot see, a link whose label names a different entity, a fact
parked in ``extra`` beside the declared field that should hold it, two entities that are one, two
entities answering to one alias. Each rule is stated here once and run in two
places: before a write lands (refused, with the fix) and by the doctor over files that arrived
without a write (a hand edit, a pull, a migration). No kind is named here, and a code span or
fenced block is never read as a link.

Two halves:

- :func:`entity_findings` — one entity against the rules, reading the names of what it links
  through a :class:`NameIndex`: the store's at write time, :class:`EntityNames` in the doctor.
  ``ValidationService.validate_entity`` runs it, so a write and the doctor cannot disagree.
- :func:`content_findings` — the doctor's cross-entity pass: the same title twice under one
  parent, the same long body twice, an alias or handle twice in a scope, a name that hides one
  around it. A write checks the first and third against the index for what it adds
  (:func:`twin_findings`, :func:`alias_clashes`); the second is advice and the fourth is the
  doctor's alone.

:func:`duplicate_groups` and :func:`path_links` are shared with the content lift, which
proposes survivors and rewrites links from the same findings.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

from any_markdown import ATX_HEADING_RE, Markdown
from lean_wire import is_empty

from a2kay.core.action_items import parse_section
from a2kay.core.call_attribution import Known
from a2kay.core.call_attribution import name_keys as call_name_keys
from a2kay.core.call_evidence import Turn, parse_turns, score
from a2kay.core.link import Link
from a2kay.core.lists import item_field_specs
from a2kay.core.sections import section
from a2kay.core.uri import canonical_id, resolution_key
from a2kay.core.vault_format import PREDATES_PROVENANCE
from a2kay.services.excerpts import advice as excerpt_advice
from a2kay.services.excerpts import record_text_of
from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.schema import CheckName, EntityType, NoveltySpec
    from a2kay.services.excerpts import RecordText

#: A body shorter than this is a template or a stub; two of them agreeing says nothing.
MIN_DUPLICATE_BODY = 200

_MARKUP = ("[[", "](", "|")
#: ``[label](target)`` — a markdown link. Images (``![…]``) are excluded by the caller.
_MD_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]+)\)")
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_WORD = re.compile(r"\w+")
#: What makes a statement lean on where it was said (ADR 0055): a pronoun or a date relative to the occasion.
#: ``this``/``that`` count only before a noun that points at the occasion; alone they are mostly relative
#: pronouns ("gates that decide") and no sign the sentence leans on its record.
_OCCASION = "call|meeting|conversation|session|discussion|chat|thread|email|message|point|time|week|day|morning|afternoon"
_DEICTIC = re.compile(rf"\b(?:(?:this|that) (?:{_OCCASION})|they|here|there|today|tonight|next week|tomorrow|yesterday)\b", re.IGNORECASE)
#: A backslash-quote whose backslash is not itself escaped.
_ESCAPED_QUOTE = re.compile(r'(?<!\\)\\"')
#: Two titles whose word sets overlap this much (Jaccard) say one thing (ADR 0055).
NEAR_DUPLICATE = 0.6

#: The five tests of an observation, in one line, for the refusals and warnings that apply them (a2kay-ba8o.52).
#: The whole rule is in ``intro(kinds=["observation"])``.
OBSERVATION_RULE = "observation tests, in order: act (who said, did or measured what, when), task, one point, new, bears; see intro"


@dataclass(frozen=True)
class ContentFinding:
    """One cross-entity finding: its check, the kind it is about, and a reason naming the entities."""

    check: CheckName
    type: str
    reason: str


@dataclass(frozen=True)
class PathLink:
    """A prose markdown link to a ``.md`` path: what it shows, where it points, where it is."""

    label: str
    target: str
    span: tuple[int, int]


class NameIndex(Protocol):
    """What the label rule reads about the entities a link names.

    ``entity`` is the entity at an anchored ``type/id`` (``None`` for none: a waiting link is
    another rule's); ``holders`` the anchors of every entity answering to a name, case-folded.
    """

    def entity(self, ref: str) -> Entity | None: ...

    @property
    def vault(self) -> Path | None:
        """The vault's root, so a local path inside it is not outside it; ``None`` when unknown (every local path is then outside)."""
        ...

    def holders(self, name: str) -> set[str]: ...

    def first_name_holders(self, first_name: str) -> dict[str, str]:
        """The persons whose name starts with ``first_name`` and goes on: ``{type/id: title}``, for the ambiguous-name rule."""
        ...

    def record_text(self, ref: str) -> RecordText | None:
        """What the record at ``type/id`` offers to quote (ADR 0065); ``None`` when it has no transcript or projection."""
        ...


class EntityNames:
    """A :class:`NameIndex` over entities already read: the doctor's, over the files it walked."""

    def __init__(
        self,
        entities: Sequence[Entity],
        schemas: Mapping[str, EntityType],
        folders: Mapping[str, Path] | None = None,
        vault: Path | None = None,
    ) -> None:
        self.vault = vault
        self._by_ref = {short_ref(e): e for e in entities}
        self._folders = folders or {}
        self._owner: dict[str, set[str]] = {}
        for entity in entities:
            for key in name_keys(entity, schemas.get(entity.type)):
                self._owner.setdefault(key.casefold(), set()).add(short_ref(entity))

    def entity(self, ref: str) -> Entity | None:
        return self._by_ref.get(ref)

    def holders(self, name: str) -> set[str]:
        return self._owner.get(resolution_key(name).casefold(), set())

    def first_name_holders(self, first_name: str) -> dict[str, str]:
        key = resolution_key(first_name).casefold() + " "
        return {
            ref: entity.title or ref
            for ref, entity in self._by_ref.items()
            if entity.type == "person" and any(n.casefold().startswith(key) for n in names_of(entity, None))
        }

    def record_text(self, ref: str) -> RecordText | None:
        """The text of a walked record's transcript or written projection; ``folders`` maps a ref to its attachments folder."""
        entity, folder = self._by_ref.get(ref), self._folders.get(ref)
        if entity is None or entity.meta is None or folder is None:
            return None
        return record_text_of(entity.type, entity.meta.attachments, folder)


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


#: Words that join a name to nothing: a label sharing only these with a target does not name it.
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
    ]
)


def _is_code(word: str) -> bool:
    """A model number or SKU (``GQ800A``): letters and digits together."""
    return len(word) >= 4 and any(c.isdigit() for c in word) and any(c.isalpha() for c in word)


def _shares_a_name_word(label: str, names: Iterable[str]) -> bool:
    """Whether ``label`` has a word, other than a stopword, that is a word of one of ``names``, or a code written
    inside a longer code of theirs (``GQ800A`` in ``65GQ800A``: a part number carries its series and size)."""
    mine = _words(label) - _STOPWORDS
    theirs = set().union(*(_words(n) for n in names)) - _STOPWORDS
    return bool(mine & theirs) or any(_is_code(w) and any(w in t for t in theirs) for w in mine)


#: A quotation: straight double quotes, or curly double or single ones. A lone straight ``'`` is an apostrophe
#: (``isn't``) and opens nothing; an unclosed quote is not a quotation.
_QUOTED = re.compile(r'"[^"]*"|\u201c[^\u201d]*\u201d|\u2018[^\u2019]*\u2019')


def _aliases(entity: Entity) -> list[str]:
    aliases = entity.fields.get("aliases")
    return [str(a) for a in cast("list[object]", aliases)] if isinstance(aliases, list) else []


def names_of(entity: Entity, schema: EntityType | None) -> list[str]:
    """Every name an entity answers to as people write it: title, aliases, handle (``ADR 0007``)."""
    return [n for n in (entity.title, *_aliases(entity), handle_label(entity, schema)) if n]


def name_keys(entity: Entity, schema: EntityType | None) -> set[str]:
    """Every key a link to the entity may be written with: its names, its id and its ``type/id``."""
    return {resolution_key(n) for n in (*names_of(entity, schema), entity.id, short_ref(entity))}


def handle_label(entity: Entity, schema: EntityType | None) -> str | None:
    """The handle an entity is numbered by under its parent as people write it (``ADR 0007``), else ``None``."""
    return schema.handle_label(entity.fields.get("handle")) if schema is not None else None


def _anchored_links(entity: Entity, schema: EntityType | None) -> Iterable[tuple[str, str, str]]:
    """``(type/id, label, where)`` for every anchored link with a label: body, then link fields."""
    for link in Markdown(entity.body).wikilinks:
        if link.name and "/" in link.anchor:
            yield resolution_key(link.anchor), link.name, "body"
    for spec in schema.fields if schema is not None else ():
        if spec.link_target is None:
            continue
        raw = entity.fields.get(spec.name)
        values = cast("list[object]", raw) if isinstance(raw, list) else [raw]
        for value in values:
            if isinstance(value, Link) and value.ref is not None and value.text:
                yield value.ref.anchor, value.text, spec.name


# --- one entity ------------------------------------------------------------------------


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
    out = _title_findings(entity)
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
        before = set(_anchored_links(held, schema)) if held is not None else set()
        for target_ref, label, where in _anchored_links(entity, schema):
            if (target_ref, label, where) in before:
                continue
            target = names.entity(target_ref)
            if target is not None and not (entity.id and target_ref == short_ref(entity)):
                out.extend(_label_finding(target, label, where, names, schemas.get(target.type)))
    out.extend(_extra_findings(entity, schema, item_list))
    out.extend(_standalone_findings(entity, schema))
    out.extend(_action_item_findings(entity, schema))
    out.extend(_ambiguous_name_findings(entity, schema, names, held))
    out.extend(_unmatched_speaker_findings(entity, schema))
    out.extend(excerpt_advice(entity, schema, names))
    out.extend(_circular_evidence(entity, names))
    out.extend(_stage_findings(entity, schema, names))
    out.extend(_unbacked_project_findings(entity, names, held))
    out.extend(_local_path_findings(entity, names))
    return out


#: An attribution row that is evidence by itself: the attribute-calls job found the target strongly, or the owner said so.
_BACKING_ROW = frozenset({"auto", "confirmed"})


def _unbacked_project_findings(entity: Entity, names: NameIndex | None, held: Entity | None) -> list[Finding]:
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
        known = Known(anchor, project.title or "", tuple(_aliases(project)))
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
    return [Known(short_ref(org), org.title or "", tuple(_aliases(org))) for org in orgs if org is not None]


def _rows(value: object) -> list[Mapping[str, Any]]:
    items: list[object] = cast("list[object]", value) if isinstance(value, list) else []
    return [cast("Mapping[str, Any]", i) for i in items if isinstance(i, dict)]


#: A home-relative (``~/…``), POSIX user-directory (``/Users/…``, ``/home/…``) or Windows drive (``C:\…``) path in prose.
#: A word character, ``/`` or ``:`` before it means it is the tail of a URL or a longer path, not a path of its own.
_LOCAL_PATH = re.compile(r"(?<![\w/:.~])(?:~/|/(?:Users|home)/|[A-Za-z]:\\)[^\s)\]>\"'`]+")


def local_paths(text: str) -> list[str]:
    """Each local file path ``text`` names in prose (a code span or fenced block is never read), trailing punctuation dropped."""
    doc = Markdown(text)
    found = (m for m in _LOCAL_PATH.finditer(text) if not doc.is_code(m.start()))
    return list(dict.fromkeys(m.group(0).rstrip(".,;:!?") for m in found))


def _inside(path: str, vault: Path) -> bool:
    expanded = Path(path).expanduser()
    return expanded == vault or vault in expanded.parents


def _local_path_findings(entity: Entity, names: NameIndex | None) -> list[Finding]:
    """``local_path_outside_vault``: the body or a text field names a file on the writer's machine outside the
    vault (``~/Documents/Agents/Claude/x.md``). It may never have migrated, and no reader can follow it. Warn, never refuse."""
    vault = names.vault if names is not None else None
    places = {"body": entity.body, **{k: v for k, v in entity.fields.items() if isinstance(v, str)}}
    out: list[Finding] = []
    for where, text in places.items():
        for path in local_paths(text):
            if vault is None or not _inside(path, vault):
                reason = f"{where}: {path} is a file on this machine outside the vault; file it as an entity"
                out.append(Finding("local_path_outside_vault", reason, field=where, facts={"path": path}))
    return out


#: Strengths that claim more than someone's say-so; an observation resting on its own research's doc cannot back them.
_STRONG = frozenset({"documented", "measured"})


def _circular_evidence(entity: Entity, names: NameIndex | None) -> list[Finding]:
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


def _stage_findings(entity: Entity, schema: EntityType, names: NameIndex | None) -> list[Finding]:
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


#: How many unreadable lines one finding names; the rest are counted.
_NAMED_LINES = 5
ACTION_ITEM_FORMAT = "- [ ] (owner) text"


def _action_item_findings(entity: Entity, schema: EntityType) -> list[Finding]:
    """``action_item_line``: the kind's action-items section holds a line the grammar cannot read, so the
    item would be lost to every list of tasks (ADR 0075). The reason names each line and the format that works."""
    if schema.action_items is None:
        return []
    text = section(entity.body, schema.action_items)
    if text is None:
        return []
    unparsed = [line.strip() for line in parse_section(text).unparsed]
    if not unparsed:
        return []
    shown = "; ".join(f"`{line}`" for line in unparsed[:_NAMED_LINES])
    more = f" (and {len(unparsed) - _NAMED_LINES} more)" if len(unparsed) > _NAMED_LINES else ""
    reason = (
        f"body: the Action items section holds {len(unparsed)} line(s) outside the format: {shown}{more}. "
        f"Write each item as `{ACTION_ITEM_FORMAT}` (`[x]` when done, an optional trailing `📅 YYYY-MM-DD`; "
        "the owner is `me`, `others` or `others — Name`), or write `_(none)_` when there are none."
    )
    return [Finding("action_item_line", reason, field="body", facts={"lines": unparsed, "format": ACTION_ITEM_FORMAT})]


def _ambiguous_name_findings(entity: Entity, schema: EntityType, names: NameIndex | None, held: Entity | None) -> list[Finding]:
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


def _unmatched_speaker_findings(entity: Entity, schema: EntityType) -> list[Finding]:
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


def plain_quotes(body: str) -> str:
    """``body`` with each ``\\"`` outside code written as ``"``: an agent whose encoder escaped twice leaves the
    backslash in the text, and the one fix is to drop it (ADR 0072). Code is the author's and stays. Idempotent;
    an escaped backslash before a quote (``\\\\"``) is a backslash, not an escape."""
    if '\\"' not in body:
        return body
    doc = Markdown(body)
    out = body
    for m in reversed([m for m in _ESCAPED_QUOTE.finditer(body) if not doc.is_code(m.start())]):
        out = out[: m.start()] + '"' + out[m.end() :]
    return out


def _standalone_findings(entity: Entity, schema: EntityType) -> list[Finding]:
    """``unresolved_deictic``: a ``standalone`` field's text holds a pronoun or a relative date, so it reads
    right only beside the record it came from. Advice: the write lands and is told what to name."""
    out: list[Finding] = []
    for spec in schema.fields:
        value = entity.fields.get(spec.name)
        if not spec.standalone or not isinstance(value, str):
            continue
        own = _QUOTED.sub(" ", value)  # what is quoted is someone's word, not the author's context
        words = sorted({m.group(0).lower() for m in _DEICTIC.finditer(own)})
        if words:
            reason = (
                f"{spec.name}: {value!r} leans on where it was said ({', '.join(words)}); "
                f"name who and what, and give the date, so it reads alone ({OBSERVATION_RULE})"
            )
            out.append(Finding("unresolved_deictic", reason, field=spec.name, facts={"words": words}))
    return out


def _title_findings(entity: Entity) -> list[Finding]:
    """``title_markup``: a title is plain text. A missing title is the kind's ``required_field``."""
    title = entity.title or ""
    marks = [mark for mark in _MARKUP if mark in title]
    if not marks:
        return []
    plain = Markdown(title).replace_wikilinks(lambda link: link.display).text if "[[" in title else title
    reason = f"title: {title!r} holds link markup ({' '.join(marks)}); a title is plain text — write {plain.replace('|', ' ')!r}"
    return [Finding("title_markup", reason, field="title")]


def _label_finding(target: Entity, label: str, where: str, names: NameIndex, schema: EntityType | None) -> list[Finding]:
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
    shares = _shares_a_name_word(label, (*known, target.id))
    elsewhere = sorted(names.holders(label) - {ref})
    if shares and not elsewhere:
        return []
    title = f"title {target.title!r}" if target.title else "no title"
    aliases = ", ".join(repr(a) for a in _aliases(target)) or "none"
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
        for anchor, label, where in _anchored_links(source, schemas.get(source.type)):
            if anchor != ref or resolution_key(label) not in gone or resolution_key(label) in keys:
                continue
            if _shares_a_name_word(label, (*names_of(target, schema), target.id)):
                continue
            reason = (
                f"{short_ref(source)} {where}: [[{ref}|{label}]] is labelled with {label!r}, an alias this update removes from {ref}. "
                f"Relabel that link with one of {ref}'s names, or keep {label!r} in its aliases"
            )
            facts = {"target": ref, "label": label, "used_by": short_ref(source), "in": where}
            out.append(Finding("link_label_mismatch", reason, field="aliases", facts=facts))
    return out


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


def _extra_findings(entity: Entity, schema: EntityType, item_list: Entity | None = None) -> list[Finding]:
    """``known_key_in_extra``: a declared field's value parked in ``extra``. When the field would not
    take the value (an enum that does not list it), moving it is no fix: say so, and what it takes.
    A field its list's ``item_fields`` declare is named so, with all of them: nothing else says
    that an item's list gives it fields."""
    specs = {f.name: f for f in schema.fields}
    extra = cast("dict[str, Any]", entity.fields.get("extra") or {})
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
        facts: dict[str, Any] = {"key": key}
        if item_list is not None and key in item_fields:
            reason += (
                f". {key} is one of the item_fields of {short_ref(item_list)} ({', '.join(item_fields)}): an item's own top-level field"
            )
            facts["item_fields"] = item_fields
        out.append(Finding("known_key_in_extra", reason, field="extra", facts=facts))
    return out


def _comparable(value: object) -> Any:
    if isinstance(value, Link):
        return value.anchor
    if isinstance(value, list):
        return [_comparable(v) for v in cast("list[object]", value)]
    if isinstance(value, dict):
        return {str(k): _comparable(v) for k, v in cast("dict[object, object]", value).items()}
    return str(value).strip()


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
    items = value if isinstance(value, (list, tuple, set, frozenset)) else [value]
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


def _given_keys(entity: Entity, schema: EntityType | None) -> dict[str, str]:
    """``folded key -> the name as written`` for each alias and handle: the names an author gives,
    which ADR 0050 makes unique in their scope. A title is a description, not a given name."""
    names = [*_aliases(entity), *([label] if (label := handle_label(entity, schema)) else [])]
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
        named = [e for e in holders if key in _given_keys(e, schemas.get(e.type))]
        if len(holders) > 1 and named:
            refs = ", ".join(sorted(short_ref(e) for e in holders))
            name = _given_keys(named[0], schemas.get(named[0].type))[key]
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
        for key, name in _given_keys(entity, schemas.get(entity.type)).items():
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
    a, b = _words(_LEADING_DATE.sub("", first or "")), _words(_LEADING_DATE.sub("", second or ""))
    return len(a & b) / len(a | b) if a and b else 0.0


_ANCHOR = re.compile(r"\[\[([^|\]]+)")


def link_anchors(raw: object) -> set[str]:
    """The ``type/id`` (or text, while it waits) each link of a field's value names, read or still stored."""
    values = cast("list[object]", raw) if isinstance(raw, list) else [raw]
    out: set[str] = set()
    for value in values:
        if isinstance(value, Link):
            out.add(value.anchor)
        elif isinstance(value, str) and value.strip():
            found = _ANCHOR.match(value.strip())
            out.add(found[1].strip() if found else value.strip())
    return out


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
    found = [m[1].strip() for m in _ANCHOR.finditer(reason) if "/" in m[1]]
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


__all__ = [
    "MIN_DUPLICATE_BODY",
    "NEAR_DUPLICATE",
    "ContentFinding",
    "EntityNames",
    "NameIndex",
    "PathLink",
    "alias_clashes",
    "body_digest",
    "content_findings",
    "duplicate_groups",
    "entity_findings",
    "extra_known_keys",
    "handle_label",
    "intended_shadows",
    "link_anchors",
    "name_findings",
    "name_keys",
    "names_of",
    "near_duplicate_reason",
    "near_duplicates",
    "normalized_title",
    "path_links",
    "plain_quotes",
    "shadow_clashes",
    "short_ref",
    "sources_lost",
    "title_overlap",
    "twin_findings",
]
