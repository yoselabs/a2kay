"""Discovery section assemblers for `meta.intro` (ADR 0015).

Each assembler is a pure function over the already-DI'd stores; it reads
existing sources only (never mutates) and returns one typed section model. The
MetaRouter orchestrates which sections to build and applies the token tier; the
assemblers own the source-mapping and graceful degradation.

Token tiers (progressive disclosure): prose sections honour ``prose_chars`` —
L0 keeps the whole paragraphs and rules that fit ``_L0_PROSE_CHARS``, never half of one, and
says how many it left out; L1 passes the full body. List
sections honour ``max_entities`` and report ``shown``/``total`` so a truncated
L0 manifest still tells the agent more exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from partial_time import format_interval

from a2kay.core import constitution as constitution_svc
from a2kay.core import uri as kay_uri
from a2kay.core import vault_paths
from a2kay.core.coerce import str_seq
from a2kay.core.link import Link
from a2kay.core.schema import children_of
from a2kay.core.sensitivity import FULL, level_of
from a2kay.core.typed_errors import EntityUnreadableError, InvalidArgumentError, NotFoundError, UnknownTypeError
from a2kay.services.addressing import ref_of
from a2kay.services.asks import open_asks
from a2kay.services.files.placement import profile_kernel_path
from a2kay.services.files.walk import iter_indexable, read_document
from a2kay.services.graph_inline_index import inline_fields
from a2kay.services.graph_store import Predicate, Sort
from a2kay.services.ontology_store import require_type
from a2kay.wire.models import (
    AskLine,
    AsksSection,
    ConstitutionSection,
    CopilotSection,
    InlineCount,
    KindAspect,
    KindBody,
    KindField,
    KindLink,
    KindStructure,
    MapKind,
    MapSection,
    ProfileBacklink,
    ProfileStaleness,
    ProfileSuggestResult,
    RecentEntity,
    RecentRow,
    RefTitle,
    Route,
    SkillLine,
    SkillsSection,
    StatsSection,
    TypeCount,
    TypeLine,
    TypeStructure,
    UserSection,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence
    from pathlib import Path

    from a2kay.core.constitution import Constitution
    from a2kay.core.layout import VaultLayout
    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphReads, Node
    from a2kay.services.ontology_store import OntologyStore

_L0_PROSE_CHARS = 600


#: Where a block of prose starts: a blank line, or a list item at the margin.
_BLOCK = re.compile(r"\n\s*\n|\n(?=(?:[-*+]|\d+[.)])\s)")
_SENTENCE_END = re.compile(r"[.!?](?=\s)")


def _truncate(text: str, *, detail: bool) -> str:
    """Prose within the L0 budget, cut only between whole paragraphs or list items; the full body at L1.

    A rule cut mid-sentence reads as a different rule (the vault's second bullet ended at "resolves
    only while glo…", a2kay-6x01.4), so a cut drops whole blocks and says how many are left and how
    to read them. A first block longer than the budget alone is cut at its last whole sentence.
    """
    text = text.strip()
    if detail or len(text) <= _L0_PROSE_CHARS:
        return text
    blocks = [b.strip() for b in _BLOCK.split(text) if b.strip()]
    kept: list[str] = []
    for block in blocks:
        if len("\n\n".join([*kept, block])) > _L0_PROSE_CHARS:
            break
        kept.append(block)
    if not kept:
        head = blocks[0][:_L0_PROSE_CHARS]
        ends = list(_SENTENCE_END.finditer(head + " "))
        kept = [head[: ends[-1].end()] if ends else head.rsplit(" ", 1)[0]]
    left = len(blocks) - len(kept)
    more = f"{left} more paragraph(s) or rule(s)" if left else "the rest of this paragraph"
    return "\n".join(kept) + f"\n\n[… {more} — call with detail=True]"


def _path_mtime(vault_root: Path, rel_path: str | None) -> float:
    """File mtime of a vault-relative path (0.0 when absent/unreadable)."""
    if not rel_path:
        return 0.0
    try:
        return (vault_root / rel_path).stat().st_mtime
    except OSError:
        return 0.0


def _body(vault: Path, rel: str) -> str | None:
    """The body of the markdown file at ``rel``, or ``None`` if it is missing or unreadable."""
    doc = read_document(vault, rel)
    return doc.body if doc is not None else None


def _is_stub(vault: Path, rel: str) -> bool:
    """A `*.distilled.md` is a stub if absent or carries no substantive body.

    Distilled overlays are regen targets (ADR 0037); until regen runs they are
    placeholders. We treat HTML-comment-only / near-empty bodies as stubs so the
    `user`/`memory` sections fall back to the hand-authored kernel.
    """
    body = _body(vault, rel)
    if body is None:
        return True
    # Drop HTML comments and whitespace; a stub has almost nothing left.
    stripped = body.replace("<!--", "").replace("-->", "")
    return len(stripped.strip()) < 20


# --- assemblers --------------------------------------------------------------


def copilot_section(layout: VaultLayout, *, detail: bool = False) -> CopilotSection:
    path = layout.prompt_path
    if not path.exists():
        return CopilotSection(text=None)
    return CopilotSection(text=_truncate(constitution_svc.without_comments(path.read_text(encoding="utf-8")).strip(), detail=detail))


_FIX_MISSING = (
    "No owner profile. Ask the owner, then create one: "
    'create(type="profile", id="me", title=<their name>, fields={"aliases": [...]}). '
    "Never create it silently."
)
_FIX_FALLBACK = (
    "No owner profile; `person` is the self-tagged person, shown by ref and title only. "
    'Ask the owner, then create one: create(type="profile", id="me", title=<their name>).'
)


def user_section(
    layout: VaultLayout, schemas: dict[str, EntityType], graph: GraphReads | None = None, *, detail: bool = False, visibility: Visibility
) -> UserSection:
    """Who the owner is, in a fixed order (06-orientation §4.1), and which answer it is.

    1. The profile kernel: its title, aliases and body (its regenerated overlay's body
       when that is real) — ``ok``.
    2. No kernel, a person tagged ``self``: that person's ref and title and nothing else —
       its body and other fields may be sensitive — ``fallback``, with ``fix``.
    3. Neither: ``missing``, with ``fix``. Never a bare ``null``.

    Where the kernel lives is asked for, never spelled: `profile_kernel_path` reads the
    `profile` kind's own `file_pattern`.
    """
    vault = layout.vault_root
    kernel = profile_kernel_path(schemas)
    doc = read_document(vault, kernel)
    if doc is not None:
        distilled = vault_paths.derived_sibling(kernel)
        use_overlay = not _is_stub(vault, distilled)
        body = _body(vault, distilled) if use_overlay else doc.body
        title = doc.frontmatter.get("title")
        aliases = doc.frontmatter.get("aliases")
        return UserSection(
            status="ok",
            ref="profile/me",
            name=str(title) if title else None,
            aliases=list(str_seq(aliases)) or None,
            text=_truncate(body or "", detail=detail) or None,
        )
    person = _self_person(graph, visibility) if graph is not None else None
    if person is not None:
        return UserSection(status="fallback", person=person, fix=_FIX_FALLBACK)
    return UserSection(status="missing", fix=_FIX_MISSING)


def _self_person(graph: GraphReads, visibility: Visibility) -> RefTitle | None:
    """The one person tagged ``self``, by ref and title; ``None`` for none or several, or
    when that person is withheld from the caller."""
    found = graph.query_nodes(type_="person", where={"tags": "self"}, limit=2)
    if len(found) != 1 or not visibility.admits(found[0].sensitivity_eff):
        return None
    return RefTitle(ref=f"{found[0].type}/{found[0].id}", title=found[0].title)


#: Kinds the map lists at L0; L1 lists every kind with an entity.
MAP_KINDS_L0 = 6
#: Recent entities per kind on the map, at L0 and at L1.
MAP_RECENT = (2, 5)
#: The class of a status enum whose values are "live" (mcp-wire-v2 D17).
LIVE = "live"
#: The class of a status enum whose values are still to be handled — the inbox.
OPEN = "open"


def _lifecycle_field(schema: EntityType | None, class_name: str) -> FieldSpec | None:
    """The kind's field whose lifecycle classes include ``class_name``: ``status`` first."""
    if schema is None:
        return None
    fields = sorted(schema.fields, key=lambda f: f.name != "status")
    return next((f for f in fields if f.classes and class_name in f.classes), None)


def map_section(ontology: OntologyStore, graph: GraphReads, *, detail: bool = False, visibility: Visibility) -> MapSection:
    """The vault's shape from the graph, on each call: kinds by count, live and recent, and
    the one call for each everyday question this vault can answer (no LLM, no job, no state).
    Counted and listed over what ``visibility`` admits only."""
    counts: dict[str, int] = {}
    for n in graph.all_nodes(visibility=visibility):
        if n.derived_from is None and n.type in ontology.schemas:
            counts[n.type] = counts.get(n.type, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    shown = ranked if detail else ranked[:MAP_KINDS_L0]
    recent_n = MAP_RECENT[1] if detail else MAP_RECENT[0]
    kinds: list[MapKind] = []
    for kind, count in shown:
        schema = ontology.schemas.get(kind)
        live_field = _lifecycle_field(schema, LIVE)
        live = None
        if live_field is not None and live_field.classes is not None:
            members = tuple(live_field.classes[LIVE])
            live = len(graph.match_uris(type_=kind, predicates=[Predicate(live_field.name, "=", "any", members)], visibility=visibility))
        rows, _total = graph.query_page(type_=kind, sort=Sort("when", "when", descending=True), limit=recent_n, visibility=visibility)
        recent = [RecentRow(ref=ref_of(n.uri), title=n.title, when=_when(n)) for n, _ in rows]
        kinds.append(MapKind(kind=kind, count=count, live=live, recent=recent))
    return MapSection(kinds=kinds, routes=routes(ontology, [k for k, _ in ranked]))


def _when(node: Node) -> str | None:
    return format_interval(node.when_lo, node.when_hi) if node.when_lo and node.when_hi else None


def routes(ontology: OntologyStore, kinds_by_count: Sequence[str]) -> list[Route]:
    """One route per everyday question this vault can answer, each a call written out.

    A route is rendered only when every kind, field and lifecycle class it names exists
    here; a contract test runs every rendered call (mcp-surface).
    """
    schemas = ontology.schemas
    out = [
        Route(ask="Who is the owner?", call='intro(sections=["user"])'),
        Route(ask="What is new lately?", call='find(order="-when", limit=10)'),
    ]
    live_kind = next((k for k in kinds_by_count if _lifecycle_field(schemas.get(k), LIVE) is not None), None)
    if live_kind is not None:
        field = _lifecycle_field(schemas.get(live_kind), LIVE)
        assert field is not None  # noqa: S101 — found just above
        out.append(Route(ask="What is live now?", call=f'find(type="{live_kind}", where={{"{field.name}": "@{LIVE}"}}, order="-when")'))
    inbox = _lifecycle_field(schemas.get("inbox"), OPEN)
    if inbox is not None:
        out.append(Route(ask="What is in the inbox?", call=f'find(type="inbox", where={{"{inbox.name}": "@{OPEN}"}}, order="when")'))
    latest = next((k for k in ("journal", "conversation") if k in schemas), None)
    if latest is not None:
        out.append(Route(ask=f"The latest {latest}", call=f'find(type="{latest}", order="-when", limit=1)'))
    out.append(
        Route(
            ask="Open an old code (R189, P160) or a name; a code is an alias, not an id: research/189 is another entity",
            call='find(text="R189")',
        )
    )
    out.append(
        Route(
            ask="A question in your words, and other wordings of it; rows show passages (read(ref, section) opens one) and links",
            call='find(text=["what did we decide about caching", "cache TTL decision"])',
        )
    )
    top = next(iter(kinds_by_count), None) or next(iter(sorted(schemas)), None)
    if top is not None:
        out.append(Route(ask=f"What fields does a {top} have?", call=f'intro(kind="{top}")'))
    return out


def kind_structure(
    ontology: OntologyStore,
    kind: str,
    *,
    constitution: Constitution | None = None,
    omit_base: bool = False,
    sent: set[str] | None = None,
) -> KindStructure:
    """One kind's whole contract: what ``intro(kind=…)`` returns (ADR 0052).

    Every rule a write of the kind applies is here, read off the kind itself: its fields with
    the conditions that require them, its body policy and when an expected body may stay empty,
    the other conditions, what an id is and how one is minted, its handle, where its file goes,
    how a file is attached, its unique fields, and the vault's ``constitution`` sections scoped to
    its fields. ``ontology.describe`` reads the same kind through the same helpers.

    ``omit_base`` leaves out what every kind shares: the fields it inherits from ``base`` and
    does not override, and the attach shape (a2kay-6x01.5) — said once, not once a kind.

    ``sent`` holds the constitution sections an earlier kind of the same call already carried: a section
    in it is left out here, and the ones this kind adds are put in it (a2kay-wl94.4).
    """
    schemas = ontology.schemas
    inline = ontology.inline_kinds
    if kind not in schemas and kind in inline:
        item = inline[kind]
        holders = sorted(s.name for s in schemas.values() for f in s.fields if f.node_kind == kind)
        fields = [field_definition(f) for f in item.fields]
        return KindStructure(kind=kind, when_to_use=item.when_to_use, fields=fields, inline_in=holders or None)
    schema = require_type(schemas, kind)
    parents = [KindLink(kind=p, when_to_use=schemas[p].when_to_use if p in schemas else "") for p in sorted(schema.parents)]
    children = [KindLink(kind=child, when_to_use=schemas[child].when_to_use) for child in children_of(kind, schemas.values())]
    scoped: list[str] = constitution.scoped_to({f.name for f in schema.fields}) if constitution is not None else []
    if sent is not None:
        scoped = [body for body in scoped if body not in sent]
        sent.update(scoped)
    return KindStructure(
        kind=kind,
        when_to_use=schema.when_to_use,
        guidance=" ".join(schema.guidance.split()) or None,
        id=id_rule(schema),
        handle=schema.handle.format if schema.handle is not None else None,
        placement=placement_rule(schema),
        body=body_rule(schema),
        rules=condition_rules(schema) or None,
        must=must_lines(schema) or None,
        unique=list(schema.unique) or None,
        attach=None if omit_base else ATTACH_RULE,
        time=list(schema.time_fields) or None,
        summary=list(schema.summary) or None,
        fields=[
            field_definition(f, required_when=required_when(schema, f.name))
            for f in schema.fields
            if not f.aspects and not (omit_base and f.inherited)
        ],
        parents=parents or None,
        children=children or None,
        aspects=[
            KindAspect(name=a.name, fields=[field_definition(f) for f in a.fields], guidance=a.guidance or None)
            for a in ontology.aspects_for(kind)
        ]
        or None,
        constitution="\n\n".join(scoped) or None,
    )


#: What each id type is, and how a create that names none mints one (ADR 0050).
_ID_RULES: dict[str, str] = {
    "number": "number: minted (the highest of the kind plus one) when a create names none",
    "slug": "slug (lowercase words and hyphens): minted from the title when a create names none",
    "date": "date YYYY-MM-DD: minted from {time} when a create names none",
    "instant": "instant YYYY-MM-DD_HH-MM-SSZ (UTC): minted from {time} when a create names none; nothing else goes in it",
    "given": "given: a create names it",
}


def id_rule(schema: EntityType) -> str:
    """What an id of ``schema`` is and how it is minted, as ``intro(kind=…)`` says it."""
    return _ID_RULES[schema.id.type].format(time=" or ".join(schema.time_fields) or "the date")


def placement_rule(schema: EntityType) -> str:
    """Where an entity's file goes: its pattern, the root one, and whether a create needs a parent."""
    rule = schema.file_pattern
    if schema.root_pattern is not None:
        rule += f"; with no parent: {schema.root_pattern}"
    elif "{parent_path}" in schema.file_pattern:
        rule += f"; a create names a parent ({' or '.join(schema.parents)})"
    return rule


def body_rule(schema: EntityType) -> KindBody:
    """The body policy, and the states in which an expected body may stay empty."""
    empty = [rule.state() for rule in schema.conditions if rule.body == "optional"]
    return KindBody(policy=schema.body_policy, empty_when=empty or None)


def required_when(schema: EntityType, field: str) -> list[str] | None:
    """The states in which ``field`` is required though the kind does not require it always."""
    return [rule.describe() for rule in schema.conditions if field in rule.require] or None


def condition_rules(schema: EntityType) -> list[str]:
    """What the conditions ask beyond a required field: one of several fields, a body section, a value refused."""
    out: list[str] = []
    for rule in schema.conditions:
        when = rule.describe()
        if rule.require_one_of:
            out.append(f"when {when}: one of {', '.join(rule.require_one_of)} is required")
        if rule.require_section:
            out.append(f"when {when}: the body needs a `## {rule.require_section}` section")
        out.extend(f"when {when}: {name} may not be {', '.join(banned)}" for name, banned in rule.disallow.items())
    return out


def must_lines(schema: EntityType) -> list[str]:
    """What a write needs across several fields, one short line per rule (ADR 0062, 0065): the ``exactly_one``,
    ``any_of`` and ``at_most_one`` rules of the kind, which no field's ``required`` can say."""
    return [
        *(f"exactly one of {', '.join(r.fields)}" for r in schema.exactly_one),
        *(f"at least one of {', '.join(r.fields)}" for r in schema.any_of),
        *(f"at most one of {', '.join(r.fields)}" for r in schema.at_most_one),
    ]


#: How a file is attached to an entity, and how a binary one is read: the same for every kind,
#: because what projects is chosen by the file's format, never the kind (ADR 0054).
ATTACH_RULE = (
    'create or update with attach={local_file: <path on this host>, name?, media_type?, role?}; read it with attachment(format="text")'
)


def field_definition(spec: FieldSpec, *, required_when: list[str] | None = None) -> KindField:
    """One field with every part of its declaration (discovery-handshake, ontology-engine):
    what ``intro(kind=…)``, a field refusal and ``ontology describe`` show."""
    return KindField(
        name=spec.name,
        type=spec.type,
        required=spec.required,
        required_when=required_when,
        list=True if spec.is_list and not spec.is_set else None,
        set=True if spec.is_set else None,
        default=spec.default,
        enum=list(spec.allowed_values) if spec.allowed_values else None,
        classes={k: list(v) for k, v in spec.classes.items()} if spec.classes else None,
        one_of=spec.one_of,
        inherited_from=_BASE if spec.inherited else None,
        fields=[field_definition(f) for f in spec.fields] if spec.fields else None,
    )


#: Where an inherited field comes from: the core ``base`` definition every kind inherits.
_BASE = "base"


#: The connect-time pitch after its owner line (discovery-handshake, mcp-wire-v2 D9).
_PITCH = (
    "Typed entities, addressed type/id. Call `intro` first: kinds and counts, what is live and new, "
    "and the one call for common questions. Report friction with `feedback`."
)
_NO_OWNER = "Personal knowledge base. No owner profile yet; `intro` explains how to add one."
#: Clients truncate several servers' instructions; this one stays under the cut.
PITCH_MAX = 600


def connect_pitch(store: EntityStore, graph: GraphReads, *, visibility: Visibility) -> str:
    """The connect-time instructions: the owner line from the profile kernel, then the pitch.

    Deterministic, no LLM: the kernel's title, and its ``role`` and ``employer`` (the
    employer's title) when it carries them — never its ``legal_name`` or body.
    """
    try:
        kernel = store.get(kay_uri.ref("profile", "me"))
    except (NotFoundError, EntityUnreadableError, UnknownTypeError, InvalidArgumentError):
        return f"{_NO_OWNER} {_PITCH}"[:PITCH_MAX]
    detail = [d for d in (_text(kernel.fields.get("role")), _employer(kernel.fields.get("employer"), graph, visibility)) if d]
    owner = kernel.title or "its owner"
    line = f"Personal knowledge base of {owner}" + (f" ({', '.join(detail)})" if detail else "") + "."
    return f"{line} {_PITCH}"[:PITCH_MAX]


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _employer(value: object, graph: GraphReads, visibility: Visibility) -> str | None:
    """The employer's title: a link's target title, else the text it was written as; nothing
    for a target the caller may not see. A set of employers reads as their titles, joined."""
    if isinstance(value, list):
        titles = [t for item in cast("list[object]", value) if (t := _employer(item, graph, visibility))]
        return " / ".join(titles) or None
    if isinstance(value, Link):
        if value.ref is not None:
            node = graph.get_node(str(value.ref))
            if node is not None and not visibility.admits(node.sensitivity_eff):
                return None
            if node is not None and node.title:
                return node.title
        return value.text.strip() or None
    return _text(value)


def unindexed_files(layout: VaultLayout, graph: GraphReads) -> int:
    """Markdown in the vault that is no entity: content ``find`` cannot reach."""
    # A count of files, over every placed one: which entity a path is never shows.
    placed = {n.path for n in graph.all_nodes(visibility=FULL) if n.path}
    vault = layout.vault_root
    return sum(1 for path in iter_indexable(vault) if path.relative_to(vault).as_posix() not in placed)


def skills_section(layout: VaultLayout, *, max_entities: int = 5) -> SkillsSection:
    skills_dir = layout.skills_dir
    if not skills_dir.exists():
        return SkillsSection(skills=[])
    lines: list[SkillLine] = []
    for sub in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
        doc = read_document(layout.vault_root, str((sub / "SKILL.md").relative_to(layout.vault_root)))
        raw = doc.frontmatter.get("description") if doc is not None else None
        description = str(raw) if raw is not None else None
        lines.append(SkillLine(name=sub.name, description=description))
    return SkillsSection(skills=lines[:max_entities])


def ontology_section(ontology: OntologyStore, *, detail: bool = False) -> list[TypeLine]:
    """The routing menu: which kind to reach for.

    Tiered (lean-l0-ontology D1). L0 carries name and trigger — the whole of what
    choosing a kind needs. L1 adds the write-time structure (`shape`, `composition`);
    one kind's fields are `intro(kind=…)`.
    """
    lines: list[TypeLine] = []
    for s in ontology.schemas.values():
        line = TypeLine(name=s.name, when_to_use=s.when_to_use)
        if detail:
            line.structure = TypeStructure(
                shape=s.shape,
                composition=children_of(s.name, ontology.schemas.values()),
            )
        lines.append(line)
    return lines


@dataclass(frozen=True)
class Catalogue:
    """The menu joined to the counts: one row per file kind, and the kinds with nothing yet."""

    ontology: list[TypeLine]
    empty: list[str]


def catalogue_section(ontology: OntologyStore, graph: GraphReads, *, detail: bool = False, visibility: Visibility) -> Catalogue:
    """:func:`ontology_section` with each row's entity count, inline items under their owner.

    One enumeration for the menu and the counts (06-orientation §4.3), so a kind cannot
    have a row and no count, or a count and no row: an inline kind is
    counted under the field that holds it, never as a row. Every registered kind keeps
    its row — a fresh vault routes by them — and the ones with no entity are also named
    in ``empty``.
    """
    counts: dict[str, int] = {}
    for n in graph.all_nodes(visibility=visibility):
        counts[n.type] = counts.get(n.type, 0) + 1
    lines = ontology_section(ontology, detail=detail)
    for line in lines:
        line.count = counts.get(line.name, 0)
        schema = ontology.schemas.get(line.name)
        items = [
            InlineCount(field=f.name, kind=str(f.node_kind), count=counts.get(str(f.node_kind), 0))
            for f in inline_fields(schema)
            if counts.get(str(f.node_kind), 0)
        ]
        line.items = items or None
    return Catalogue(ontology=lines, empty=sorted(line.name for line in lines if not line.count))


def asks_section(graph: GraphReads, *, max_entities: int = 5, detail: bool = False) -> AsksSection:
    """Questions the system is waiting on the owner for (asks).

    L0 reports the count, which is enough to prompt; L1 (``detail=True``) lists them,
    oldest first, capped like the other list sections.
    """
    asks = open_asks(graph)
    if not detail:
        return AsksSection(total=len(asks))
    lines = [AskLine(id=a.id, question=a.question, about=a.about, asked_by=a.asked_by) for a in asks[:max_entities]]
    return AsksSection(asks=lines, shown=len(lines), total=len(asks))


def stats_section(layout: VaultLayout, graph: GraphReads, *, visibility: Visibility) -> StatsSection:
    """The graph's size, its broken links, and how much markdown is no entity.

    No per-kind counts: the menu's ``count`` is the one enumeration. One pass over the
    entities (an inline item counts with its owner, not on its own): those ``visibility``
    admits are ``nodes_total``, the rest are counted by level in ``sensitive``, so the two
    add up to the vault's entities. The caller learns that there is more, never what
    (entity-sensitivity). ``broken_refs`` counts only links written by entities it admits.
    """
    shown = 0
    inline = 0
    withheld: dict[str, int] = {}
    for n in graph.all_nodes(visibility=FULL):
        level = level_of(n.sensitivity_eff)
        if n.derived_from is not None:
            # Part of its entity, not counted with the entities; counted on its own, because
            # `find` lists it as a row of its kind (the two totals disagreed by these).
            inline += level is None or visibility.admits(level)
            continue
        if level is None or visibility.admits(level):
            shown += 1
        else:
            withheld[level] = withheld.get(level, 0) + 1
    return StatsSection(
        nodes_total=shown,
        inline_items=inline or None,
        broken_refs=len(graph.broken_refs_seen(visibility=visibility)),
        unindexed_files=unindexed_files(layout, graph),
        sensitive=withheld or None,
    )


_SUGGEST_GUIDANCE_WITH_KERNEL = (
    "Draft prose that enriches (does not restate) the profile kernel using these signals, "
    "show it to the user, and on approval apply it with "
    'update(ref="profile/me", version=..., body=...). Never mutate the kernel silently.'
)
_SUGGEST_GUIDANCE_NO_KERNEL = (
    "There is no profile kernel yet. Offer to create one with "
    'create(type="profile", id="me", title=...) drafted from these signals; never create it silently.'
)


def profile_suggestion(
    layout: VaultLayout,
    graph: GraphReads,
    schemas: dict[str, EntityType],
    *,
    max_backlinks: int = 10,
    max_recent: int = 5,
    visibility: Visibility,
) -> ProfileSuggestResult:
    """Assemble the non-mutating profile-kernel-edit proposal packet (ADR 0037).

    Deterministic (no LLM): the current full kernel body plus identity signals —
    backlinks projecting identity, recently-touched entities, per-type counts, and
    a staleness read. The agent drafts the edit and applies it via ``entity.update``;
    this never mutates the kernel. Degrades cleanly when the kernel is absent.
    """
    kernel_rel = profile_kernel_path(schemas)
    kernel_body = _body(layout.vault_root, kernel_rel)
    has_kernel = bool(kernel_body and kernel_body.strip())
    current_kernel = kernel_body if has_kernel else None

    # Backlinks to the profile = the entities projecting the user's identity.
    profile_uri = str(kay_uri.ref("profile", "me"))
    levels = graph.levels([e.source_uri for e in graph.backlinks(profile_uri)])
    edges = [e for e in graph.backlinks(profile_uri) if visibility.admits(levels.get(e.source_uri, 0))]
    identity_backlinks: list[ProfileBacklink] = []
    for edge in edges[:max_backlinks]:
        node = graph.get_node(edge.source_uri)
        if node is not None:
            identity_backlinks.append(ProfileBacklink(type=node.type, id=node.id, title=node.title))

    # Recently-touched entities + the activity shape (per-type counts).
    nodes = graph.all_nodes(visibility=visibility)
    ranked = sorted(nodes, key=lambda n: _path_mtime(layout.vault_root, n.path), reverse=True)
    recent = [RecentEntity(type=n.type, id=n.id, title=n.title, path=n.path) for n in ranked[:max_recent]]
    counts: dict[str, int] = {}
    for n in nodes:
        counts[n.type] = counts.get(n.type, 0) + 1
    type_counts = [TypeCount(type=k, count=c) for k, c in sorted(counts.items())]

    # Staleness: entities touched since the kernel was last hand-edited.
    kernel_mtime = _path_mtime(layout.vault_root, kernel_rel)
    touched_since = sum(1 for n in nodes if _path_mtime(layout.vault_root, n.path) > kernel_mtime)
    staleness = ProfileStaleness(
        entities_touched_since_kernel=touched_since,
        kernel_is_stale=has_kernel and touched_since > 0,
    )

    return ProfileSuggestResult(
        has_kernel=has_kernel,
        current_kernel=current_kernel,
        identity_backlinks=identity_backlinks,
        backlinks_total=len(edges),
        recent=recent,
        type_counts=type_counts,
        staleness=staleness,
        guidance=_SUGGEST_GUIDANCE_WITH_KERNEL if has_kernel else _SUGGEST_GUIDANCE_NO_KERNEL,
    )


def constitution_section(layout: VaultLayout, plugins: Collection[str], *, detail: bool = False) -> ConstitutionSection | None:
    """The ingestion-constitution spine for `intro` (ingestion-constitution, ADR 0056).

    Returns the `global` rules in the order an agent reads them (a2kay's own, then the installed
    ``plugins``' from the shipped code, then the vault's own file) + the non-`global` scope headings of
    the plugins and the vault. The scoped bodies are the write-time slice (`intro(kind=…)`), deliberately
    not inlined here. Nothing to send yields `None` (a missing constitution file is not an error).
    """
    shipped = constitution_svc.plugin_rules(plugins)
    own = constitution_svc.read(layout.constitution_path)
    engine_rules = constitution_svc.ENGINE_RULES.strip() if constitution_svc.engine_enabled(layout.vault_root) else None
    if shipped.is_empty and own.is_empty and engine_rules is None:
        return None
    return ConstitutionSection(
        engine_rules=engine_rules,
        plugin_rules=_truncate(shipped.global_body, detail=detail) if shipped.global_body is not None else None,
        vault_rules=_truncate(own.global_body, detail=detail) if own.global_body is not None else None,
        scopes=sorted({*shipped.sections, *own.sections}),
    )


__all__ = [
    "Catalogue",
    "catalogue_section",
    "connect_pitch",
    "constitution_section",
    "copilot_section",
    "field_definition",
    "kind_structure",
    "map_section",
    "ontology_section",
    "profile_suggestion",
    "routes",
    "skills_section",
    "stats_section",
    "unindexed_files",
    "user_section",
]
