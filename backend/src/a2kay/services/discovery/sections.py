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
from typing import TYPE_CHECKING, Literal

from a2kay.core import constitution as constitution_svc
from a2kay.core import uri as kay_uri
from a2kay.core.coerce import str_seq
from a2kay.core.layout import PROMPT_STUB
from a2kay.core.plugin_groups import PluginMetadata, plugin_groups
from a2kay.core.read_only import read_only
from a2kay.core.routes import cli_call, mcp_call
from a2kay.core.schema import PROVENANCE_FIELDS, EntityType, children_of
from a2kay.core.sensitivity import FULL, level_of, rank
from a2kay.core.typed_errors import InvalidArgumentError, UnknownTypeError
from a2kay.services.asks import open_asks
from a2kay.services.discovery.catalog import DiscoveryCatalog
from a2kay.services.discovery.skills import active_skills
from a2kay.services.files.placement import profile_kernel_path
from a2kay.services.files.walk import iter_indexable, read_document
from a2kay.services.graph.inline_index import inline_fields
from a2kay.services.ontology_store import require_type
from a2kay.services.query_filter import QueryShape
from a2kay.wire.models import (
    AskLine,
    AsksSection,
    ConstitutionSection,
    CopilotSection,
    DiscoveryCall,
    GroupLine,
    InlineCount,
    IntroResult,
    KindAspect,
    KindBody,
    KindField,
    KindFilter,
    KindLink,
    KindStructure,
    ProfileBacklink,
    ProfileStaleness,
    ProfileSuggestResult,
    RecentEntity,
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
    from collections.abc import Callable, Collection
    from pathlib import Path

    from a2kay.core.constitution import Constitution
    from a2kay.core.layout import VaultLayout
    from a2kay.core.schema import FieldSpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.wire.models import ModelBudgetSummary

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


# --- assemblers --------------------------------------------------------------


def copilot_section(layout: VaultLayout, *, detail: bool = False) -> CopilotSection:
    """The owner's own per-vault prompt (``.a2kay/prompt.md``); nothing when it is absent, empty or the stock stub.

    The stub a fresh vault is seeded with says only "call intro", which the caller already did (ADR 0068)."""
    path = layout.prompt_path
    if not path.exists():
        return CopilotSection(text=None)
    text = constitution_svc.without_comments(path.read_text(encoding="utf-8")).strip()
    if not text or text == constitution_svc.without_comments(PROMPT_STUB).strip():
        return CopilotSection(text=None)
    return CopilotSection(text=_truncate(text, detail=detail))


_FIX_MISSING = (
    "No owner profile. Ask the owner, then create one: "
    'create(type="profile", id="me", title=<their name>, fields={"aliases": [...]}). '
    "Never create it silently."
)
_FIX_FALLBACK = (
    "No owner profile; `person` is the self-tagged person, shown by ref and title only. "
    'Ask the owner, then create one: create(type="profile", id="me", title=<their name>).'
)


#: What the profile body is for: it is read whole by every `intro(view="user")`, so it stays a map, not the content.
PROFILE_GUIDE = (
    "Keep the profile body short: pointers to standing docs and one-line rules, not content. "
    "Long preferences belong in a doc linked from here."
)


#: How many standing docs the user view lists; the rest are counted, not shown.
STANDING_DOCS_MAX = 8


def _standing_docs(graph: GraphReads | None, visibility: Visibility) -> tuple[list[RefTitle] | None, int | None]:
    """The `working` docs the profile links, bounded: the list, and when it is cut, the total (else ``None``)."""
    if graph is None:
        return None, None
    found = graph.query_nodes(
        type_="doc", where={"status": "working"}, outgoing_of=str(kay_uri.ref("profile", "me")), limit=STANDING_DOCS_MAX + 1000
    )
    docs = sorted((n for n in found if visibility.admits(n.sensitivity_eff)), key=lambda n: n.id)
    shown = [RefTitle(ref=f"{n.type}/{n.id}", title=n.title) for n in docs[:STANDING_DOCS_MAX]]
    return shown or None, (len(docs) if len(docs) > STANDING_DOCS_MAX else None)


def user_section(
    layout: VaultLayout, schemas: dict[str, EntityType], graph: GraphReads | None = None, *, detail: bool = False, visibility: Visibility
) -> UserSection:
    """Who the owner is, in a fixed order (06-orientation §4.1), and which answer it is.

    1. The authored profile: its title, aliases and body — ``ok``. A legacy generated
       summary never replaces what the owner wrote.
    2. No kernel, a person tagged ``self``: that person's ref and title and nothing else —
       its body and other fields may be sensitive — ``fallback``, with ``fix``.
    3. Neither: ``missing``, with ``fix``. Never a bare ``null``.

    Where the kernel lives is asked for, never spelled: `profile_kernel_path` reads the
    `profile` kind's own `file_pattern`.
    """
    vault = layout.vault_root
    kernel = profile_kernel_path(schemas)
    doc = read_document(vault, kernel)
    if doc is not None and not visibility.admits(rank(doc.frontmatter.get("sensitivity"))):
        doc = None
    if doc is not None:
        title = doc.frontmatter.get("title")
        aliases = doc.frontmatter.get("aliases")
        standing, total = _standing_docs(graph, visibility)
        return UserSection(
            status="ok",
            ref="profile/me",
            name=str(title) if title else None,
            aliases=list(str_seq(aliases)) or None,
            text=_truncate(doc.body or "", detail=detail) or None,
            guide=PROFILE_GUIDE,
            standing_docs=standing,
            standing_docs_total=total,
            complete=False if total else None,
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


#: The class of a status enum whose values are "live" (mcp-wire-v2 D17).
LIVE = "live"
#: The class of a status enum whose values are still to be handled — the inbox.
OPEN = "open"

#: Where the first screen files a kind that names no group: no kind is hidden from it.
OTHER_GROUP = "other"

#: The first screen's pointer to the parent a write files under (ADR 0068): the evidence is that agents
#: found the project by a name they were given and never by a search, until a recents list stood in for one.
FIND_FIRST = (
    "File under a project, person or org found with find(type=…, text=…); never guess a ref. A summary omits a field at its kind's default."
)
#: And to what a first create of a kind needs.
NEXT = "Before creating: intro(kinds=[a,b]); a refusal names its fix. Batch: items= (writes), queries= (find), refs= (read)."


def groups_section(ontology: OntologyStore) -> list[GroupLine]:
    """The kinds by group, names only: the plugins' groups in their order, then any group a kind names alone, then ``other``.

    A kind says its ``group``; the plugin says what the group is for. Every kind is named once, so a kind
    whose file declares none is still on the first screen, in ``other``. What a kind is for is
    ``intro(kinds=[…])``'s to say, and an agent reads that before a first create anyway."""
    about = plugin_groups(ontology.installed_plugins())
    members: dict[str, list[str]] = {}
    for name in sorted(ontology.schemas):
        members.setdefault(ontology.schemas[name].group or OTHER_GROUP, []).append(name)
    order = [g for g in about if g in members]
    order += sorted(g for g in members if g not in about and g != OTHER_GROUP)
    order += [OTHER_GROUP] if OTHER_GROUP in members else []
    return [GroupLine(group=g, about=about.get(g), kinds=" ".join(members[g])) for g in order]


def read_structure(ontology: OntologyStore, kind: str, *, cli: bool = False) -> KindStructure:
    """Query routes, filter values/classes and declared relationships, without write-time rules."""
    query = QueryShape(ontology.schemas, kind)
    filters: list[KindFilter] = []
    relationships: list[KindFilter] = []
    for name in query.names():
        field = query.field(name)
        if field is None:
            continue
        info = KindFilter(
            name=name,
            type="link" if field.is_link else "bool" if field.is_bool else field.kind,
            enum=list(field.allowed) if field.allowed else None,
            classes={key: list(values) for key, values in (field.classes or {}).items()} or None,
            operators=" ".join(field.operators),
            class_operators="= !=" if field.classes else None,
        )
        (relationships if field.is_link else filters).append(info)
    shape = kind_structure(ontology, kind, cli=cli)
    return KindStructure(
        kind=kind,
        when_to_use=shape.when_to_use,
        filters=filters or None,
        relationships=relationships or None,
        time=shape.time,
        parents=shape.parents,
        children=shape.children,
        inline_in=shape.inline_in,
        routes=shape.routes,
    )


def kind_contract(
    ontology: OntologyStore, layout: VaultLayout, named: list[str], *, purpose: Literal["read", "write", "both"], cli: bool
) -> IntroResult:
    """Scoped query/write disclosure with shared definitions and explicit response limits."""
    rules = constitution_svc.plugin_rules(ontology.installed_plugins()).then(constitution_svc.read(layout.constitution_path))
    sent: set[str] = set()
    found = [_kind_card(ontology, name, purpose=purpose, rules=rules, sent=sent, batch=len(named) > 1, cli=cli) for name in named]
    catalog = DiscoveryCatalog(ontology, layout)
    guidance = list(
        dict.fromkeys(
            g for name in named for g in catalog.metadata.get(catalog.owners.get(name, ""), PluginMetadata()).guidance_for(purpose)
        )
    )
    result = IntroResult(
        kinds=found,
        purpose=purpose,
        complete=True,
        global_rules=rules.global_body if purpose != "read" else None,
        plugin_guidance=guidance or None,
        shared_fields=share_kind_fields(found) or None,
        shared_queries=share_kind_queries(found) or None,
    )
    if purpose != "read":
        result.next = "Find identities with find(type=..., text=...) or read(ref=...); never guess refs."
    if result.shared_fields or result.shared_queries:
        result.next = " ".join(
            filter(
                None,
                (
                    result.next,
                    "Card shared_fields index root shared_fields; shared_filters/shared_relationships index root shared_queries.",
                ),
            )
        )
    # One kind's write contract: the conversation kind (the largest) is 5355 bytes on a fresh vault and 6480 on the owner's,
    # which carries its own guidance, so 5400 and then 5700 refused it (2026-11-13, a2kay-97rz). Past 5700 the global rules
    # go to the constitution view as before; only the refusal waits for 7000, so the headroom is the owner's to fill.
    shed_rules_at = 5700 if len(named) == 1 else 22000
    budget = 7000 if len(named) == 1 else 22000
    if len(result.model_dump_json().encode()) > shed_rules_at and result.global_rules:
        result.global_rules, result.complete = None, False
        result.next_call = DiscoveryCall(args={"view": "constitution"})
    size = len(result.model_dump_json().encode())
    if size > budget:
        msg = f"{purpose} contract exceeds its response budget ({size} bytes, over a cap of {budget}); refused without omitting rules"
        raise InvalidArgumentError(msg, hint="request fewer kinds, or shorten the authored declaration")
    return result


def _kind_card(
    ontology: OntologyStore,
    name: str,
    *,
    purpose: Literal["read", "write", "both"],
    rules: Constitution,
    sent: set[str],
    batch: bool,
    cli: bool,
) -> KindStructure:
    """One selected kind's mode projection, keeping query support separate from write validation."""
    if name not in ontology.schemas and name not in ontology.inline_kinds:
        msg = f"unknown canonical kind: {name[:80]}"
        raise UnknownTypeError(msg, details={"type": name})
    card = (
        read_structure(ontology, name, cli=cli)
        if purpose == "read"
        else kind_structure(ontology, name, constitution=rules, sent=sent, cli=cli)
    )
    if purpose == "write":
        card.routes, card.children, card.time, card.summary = None, None, None, None
        if batch:
            for relative in card.parents or []:
                relative.when_to_use = None
    elif purpose == "both":
        read = read_structure(ontology, name, cli=cli)
        card.filters, card.relationships = read.filters, read.relationships
        card.summary = None
    return card


def share_kind_queries(kinds: list[KindStructure]) -> list[KindFilter]:
    """Share repeated query definitions while retaining each kind's predicates and relationships."""
    declarations: dict[str, list[KindFilter]] = {}
    for kind in kinds:
        for field in [*(kind.filters or []), *(kind.relationships or [])]:
            declarations.setdefault(field.model_dump_json(), []).append(field)
    common = [fields[0] for fields in declarations.values() if len(fields) > 1]
    indexes = {field.model_dump_json(): index for index, field in enumerate(common)}
    for kind in kinds:
        for member in ("filters", "relationships"):
            fields: list[KindFilter] = (kind.filters if member == "filters" else kind.relationships) or []
            setattr(kind, f"shared_{member}", [indexes[f.model_dump_json()] for f in fields if f.model_dump_json() in indexes] or None)
            setattr(kind, member, [f for f in fields if f.model_dump_json() not in indexes] or None)
    return common


def kind_structure(
    ontology: OntologyStore,
    kind: str,
    *,
    constitution: Constitution | None = None,
    sent: set[str] | None = None,
    cli: bool = False,
) -> KindStructure:
    """One kind's whole contract: what ``intro(kinds=[…])`` returns (ADR 0052).

    Every rule a write of the kind applies is here, read off the kind itself: its fields with
    the conditions that require them, its body policy and when an expected body may stay empty,
    the other conditions, what an id is and how one is minted, its handle, where its file goes,
    how a file is attached, its unique fields, and the vault's ``constitution`` sections scoped to
    its fields. ``ontology.describe`` reads the same kind through the same helpers.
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
    attach = ATTACH_RULE
    if sent is not None:  # the attach shape is the same for every kind: said once per call
        attach = None if ATTACH_RULE in sent else attach
        sent.add(ATTACH_RULE)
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
        unique=schema.unique_labels or None,
        attach=attach,
        time=list(schema.time_fields) or None,
        summary=list(schema.summary) or None,
        fields=[
            field_definition(f, required_when=required_when(schema, f.name))
            for f in schema.fields
            if not f.aspects and f.name not in ESCAPE_FIELDS
        ],
        parents=parents or None,
        children=children or None,
        aspects=[
            KindAspect(name=a.name, fields=[field_definition(f) for f in a.fields], guidance=a.guidance or None)
            for a in ontology.aspects_for(kind)
        ]
        or None,
        constitution="\n\n".join(scoped) or None,
        routes=[Route(ask=r.ask, call=cli_call(r) if cli else mcp_call(r)) for r in schema.routes] or None,
    )


def share_kind_fields(kinds: list[KindStructure]) -> list[KindField]:
    """Share exact field variants, retaining every condition and each kind's applicability."""
    declarations: dict[str, list[KindField]] = {}
    for kind in kinds:
        for field in kind.fields:
            declarations.setdefault(field.model_dump_json(), []).append(field)
    common = [fields[0] for fields in declarations.values() if len(fields) > 1]
    indexes = {field.model_dump_json(): index for index, field in enumerate(common)}
    for kind in kinds:
        kind.shared_fields = [indexes[field.model_dump_json()] for field in kind.fields if field.model_dump_json() in indexes] or None
        kind.fields = [field for field in kind.fields if field.model_dump_json() not in indexes]
    return common


#: What each id type is, and how a create that names none mints one (ADR 0050).
_ID_RULES: dict[str, str] = {
    "number": "number: minted (the highest of the kind plus one) when a create names none",
    "slug": "slug (lowercase words and hyphens): minted from the title when a create names none",
    "date": "date YYYY-MM-DD: minted from {time} when a create names none",
    "instant": "instant YYYY-MM-DD_HH-MM-SSZ (UTC): minted from {time} when a create names none; nothing else goes in it",
    "given": "given: a create names it",
}


def id_rule(schema: EntityType) -> str:
    """What an id of ``schema`` is and how it is minted, as ``intro(kinds=[…])`` says it."""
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
    ``any_of`` and ``at_most_one`` rules of the kind, which no field's ``required`` can say, and its anchored rule
    as one line."""
    return [
        *(f"exactly one of {', '.join(r.fields)}" for r in schema.exactly_one),
        *(f"at least one of {', '.join(r.fields)}" for r in schema.any_of),
        *(f"at most one of {', '.join(r.fields)}" for r in schema.at_most_one),
        *_anchor_lines(schema),
    ]


def _anchor_lines(schema: EntityType) -> list[str]:
    """The anchored rule of a kind (``EntityType.anchors``) in one line: when the anchors are the record and its
    loss, exactly one of them; with more, at least one, and still not both of the pair."""
    if not schema.anchors:
        return []
    if schema.anchors == PROVENANCE_FIELDS:
        return [f"exactly one of {', '.join(PROVENANCE_FIELDS)}"]
    return [f"at least one of {', '.join(schema.anchors)}; not both {' and '.join(PROVENANCE_FIELDS)}"]


#: How a file is attached to an entity, and how a binary one is read: the same for every kind,
#: because what projects is chosen by the file's format, never the kind (ADR 0054).
ATTACH_RULE = (
    'create or update with attach={local_file: <path on this host>, name?, media_type?, role?}; read it with attachment(format="text")'
)


def field_definition(spec: FieldSpec, *, required_when: list[str] | None = None) -> KindField:
    """One field with every part of its declaration (discovery-handshake, ontology-engine):
    what ``intro(kinds=[…])``, a field refusal and ``ontology describe`` show."""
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
        max_length=spec.max_length,
        inherited_from=_BASE if spec.inherited else None,
        fields=[field_definition(f) for f in spec.fields] if spec.fields else None,
    )


#: Escape fields a refusal names at the moment they are needed (``shadows``, ADR 0072): every kind has
#: them, no kind's contract spends bytes on them (the per-kind budget is 5,400 B). ``no_excerpt`` is not one: only the kinds that
#: enforce excerpts declare it, and their contract lists it beside ``excerpts``.
ESCAPE_FIELDS = frozenset({"shadows"})

#: Where an inherited field comes from: the core ``base`` definition every kind inherits.
_BASE = "base"


#: The connection describes capabilities only; owner context is explicit (ADR 0068).
_PITCH_HEAD = (
    "Personal knowledge base of typed entities, addressed type/id. Use find to search and read to inspect; "
    "intro discovers plugins, kinds and focused views. Discovery advertises capabilities, not stored data."
)
_FEEDBACK = " Report friction with feedback."
_SKILLS = (
    ' a2kay skills are the skill kind: find(type="skill", text=<the task>) ranks them and '
    'read(ref="skill/<name>") loads one when the user names it or the task matches; the client\'s own skills are separate and '
    "the client loads them."
)
_PITCH = _PITCH_HEAD + _FEEDBACK + _SKILLS
_READ_ONLY_PITCH = _PITCH_HEAD + _SKILLS
PITCH_MAX = 600


def connect_pitch(web_url: str | None = None) -> str:
    """Capability advertising with no owner identity, profile, preferences or mandatory first call.

    ``web_url`` is where the owner's web UI is reached: with one, the pitch tells an agent to write each entity it
    names as a link the owner can open (a2kay-x7av, ADR 0089). Stdio has none, and nothing is said.
    """
    pitch = _READ_ONLY_PITCH if read_only() else _PITCH  # a read-only server offers no `feedback` to send friction to
    if web_url is None:
        return pitch
    return f"{pitch} Name an entity in a reply as [type/id]({web_url}/e/type/id)."


def unindexed_files(layout: VaultLayout, graph: GraphReads) -> int:
    """Markdown in the vault that is no entity: content ``find`` cannot reach."""
    # A count of files, over every placed one: which entity a path is never shows.
    placed = {n.path for n in graph.all_nodes(visibility=FULL) if n.path}
    vault = layout.vault_root
    return sum(1 for path in iter_indexable(vault) if path.relative_to(vault).as_posix() not in placed)


def skills_section(graph: GraphReads, *, visibility: Visibility = FULL) -> SkillsSection:
    """The active skill entities, by name: what each does and what it needs from the client (ADR 0091)."""
    lines = [SkillLine(name=s.name, description=s.description) for s in active_skills(graph, visibility=visibility)]
    return SkillsSection(skills=lines, total=len(lines))


def ontology_section(ontology: OntologyStore, *, detail: bool = False) -> list[TypeLine]:
    """The routing menu: which kind to reach for.

    Tiered (lean-l0-ontology D1). L0 carries name and trigger — the whole of what
    choosing a kind needs. L1 adds the write-time structure (`shape`, `composition`);
    one kind's fields are `intro(kinds=[…])`.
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


def catalogue_section(ontology: OntologyStore, graph: GraphReads, *, detail: bool = False, visibility: Visibility) -> list[TypeLine]:
    """:func:`ontology_section` with each row's entity count, inline items under their owner (``sections=["ontology"]``).

    One enumeration for the menu and the counts (06-orientation §4.3), so a kind cannot
    have a row and no count, or a count and no row: an inline kind is
    counted under the field that holds it, never as a row. Every registered kind keeps its row.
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
    return lines


def asks_section(
    graph: GraphReads, *, max_entities: int | None = 5, detail: bool = False, visibility: Visibility = FULL
) -> AsksSection | None:
    """Questions the system is waiting on the owner for (asks); ``None`` when there are none.

    An unanswered ask is the one thing the first screen must not hide, and an empty list is noise.
    L0 reports the count, which is enough to prompt; L1 (``detail=True``) lists them,
    oldest first, capped like the other list sections.
    """
    asks = open_asks(graph, visibility=visibility)
    if not asks:
        return None
    if not detail:
        return AsksSection(total=len(asks))
    lines = [AskLine(id=a.id, question=a.question, about=a.about, asked_by=a.asked_by) for a in asks[:max_entities]]
    return AsksSection(asks=lines, shown=len(lines), total=len(asks))


def stats_section(
    layout: VaultLayout,
    graph: GraphReads,
    *,
    visibility: Visibility,
    model_budget: Callable[[], ModelBudgetSummary | None] = lambda: None,
) -> StatsSection:
    """The graph's size, its broken links, and how much markdown is no entity.

    No per-kind counts: the menu's ``count`` is the one enumeration. One pass over the
    entities (an inline item counts with its owner, not on its own): those ``visibility``
    admits are ``nodes_total``, the rest are counted by level in ``sensitive``, so the two
    add up to the vault's entities. The caller learns that there is more, never what
    (entity-sensitivity). ``broken_refs`` counts only links written by entities it admits.
    ``model_budget`` reads the per-job model budget; the caller supplies it, since the jobs own that read.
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
        model_budget=model_budget(),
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
    """The ``global`` rules `intro` sends, in the order an agent reads them (ADR 0056, 0068): the installed
    ``plugins``' brief, shipped with a2kay, then the vault's own file. The scoped bodies are the write-time
    slice (`intro(kinds=[…])`), deliberately not inlined here. Nothing to send yields `None`.
    """
    shipped = constitution_svc.plugin_rules(plugins)
    own = constitution_svc.read(layout.constitution_path)
    if shipped.global_body is None and own.global_body is None:
        return None
    return ConstitutionSection(
        plugin_rules=_truncate(shipped.global_body, detail=detail) if shipped.global_body is not None else None,
        vault_rules=_truncate(own.global_body, detail=detail) if own.global_body is not None else None,
    )


__all__ = [
    "catalogue_section",
    "connect_pitch",
    "constitution_section",
    "copilot_section",
    "field_definition",
    "groups_section",
    "kind_structure",
    "ontology_section",
    "profile_suggestion",
    "skills_section",
    "stats_section",
    "unindexed_files",
    "user_section",
]
