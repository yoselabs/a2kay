"""Discovery section assemblers for `meta.intro` (ADR 0015).

Each assembler is a pure function over the already-DI'd stores; it reads
existing sources only (never mutates) and returns one typed section model. The
MetaRouter orchestrates which sections to build and applies the token tier; the
assemblers own the source-mapping and graceful degradation.

Token tiers (progressive disclosure): prose sections honour ``prose_chars`` —
L0 head-truncates to ``_L0_PROSE_CHARS``, L1 passes the full body. List
sections honour ``max_entities`` and report ``shown``/``total`` so a truncated
L0 manifest still tells the agent more exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core import constitution as constitution_svc
from a2kay.core import uri as kay_uri
from a2kay.core import vault_paths
from a2kay.core.coerce import str_seq
from a2kay.core.schema import format_cardinality
from a2kay.services.asks import open_asks
from a2kay.services.files.placement import profile_kernel_path
from a2kay.services.files.walk import read_document
from a2kay.services.graph_inline_index import inline_fields
from a2kay.wire.models import (
    AskLine,
    AsksSection,
    ConstitutionSection,
    CopilotSection,
    InlineCount,
    MemorySection,
    ProfileBacklink,
    ProfileStaleness,
    ProfileSuggestResult,
    RecentEntity,
    RefTitle,
    SkillLine,
    SkillsSection,
    StatsSection,
    TypeCount,
    TypeLine,
    TypeStructure,
    UserSection,
    WhereLine,
)

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.ontology_store import OntologyStore

_L0_PROSE_CHARS = 600


def _truncate(text: str, *, detail: bool) -> str:
    """Head-truncate prose to the L0 budget; full body at L1 (``detail``)."""
    text = text.strip()
    if detail or len(text) <= _L0_PROSE_CHARS:
        return text
    return text[:_L0_PROSE_CHARS].rstrip() + "\n\n[… truncated — call with detail=True]"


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

    Distilled overlays are regen targets (ADR 0016); until regen runs they are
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
    return CopilotSection(text=_truncate(path.read_text(encoding="utf-8"), detail=detail))


_FIX_MISSING = (
    "No owner profile. Ask the owner, then create one: "
    'entity_create(type="profile", id="me", frontmatter={"title": <their name>, "aliases": [...]}). '
    "Never create it silently."
)
_FIX_FALLBACK = (
    "No owner profile; `person` is the self-tagged person, shown by ref and title only. "
    'Ask the owner, then create one: entity_create(type="profile", id="me", frontmatter={"title": ...}).'
)


def user_section(
    layout: VaultLayout, schemas: dict[str, EntityType], graph: GraphReads | None = None, *, detail: bool = False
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
            source=(distilled if use_overlay else kernel).rsplit("/", 1)[-1],
        )
    person = _self_person(graph) if graph is not None else None
    if person is not None:
        return UserSection(status="fallback", person=person, fix=_FIX_FALLBACK)
    return UserSection(status="missing", fix=_FIX_MISSING)


def _self_person(graph: GraphReads) -> RefTitle | None:
    """The one person tagged ``self``, by ref and title; ``None`` for none or several."""
    found = graph.query_nodes(type_="person", where={"tags": "self"}, limit=2)
    if len(found) != 1:
        return None
    return RefTitle(ref=f"{found[0].type}/{found[0].id}", title=found[0].title)


def memory_section(
    layout: VaultLayout,
    graph: GraphReads,
    *,
    max_entities: int = 5,
    detail: bool = False,
) -> MemorySection:
    """The newest entities by the graph's ``updated`` stamp, not by file mtime.

    A file's mtime is reset by every checkout, clone and bulk migration; the stamp is
    the server's own. Inline items are not entities and are neither listed nor counted.
    """
    ranked = graph.recent_nodes(limit=max_entities)
    recent = [RecentEntity(type=n.type, id=n.id, title=n.title, path=n.path, updated=stamp) for n, stamp in ranked]
    total = sum(1 for n in graph.all_nodes() if n.derived_from is None)

    context = None
    context_rel = str(layout.context_distilled_path.relative_to(layout.vault_root))
    if not _is_stub(layout.vault_root, context_rel):
        context = _truncate(_body(layout.vault_root, context_rel) or "", detail=detail)

    return MemorySection(recent=recent, recent_shown=len(recent), recent_total=total, context=context)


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
    """The routing menu: which kind to reach for, and where its files live.

    Tiered (lean-l0-ontology D1). L0 carries name + trigger + location — the whole of
    what choosing a kind needs. L1 adds the write-time structure (`shape`,
    `composition`), which otherwise belongs to
    `ontology.describe` at the moment an entity is actually being shaped.

    This split, plus folding `where_to_look`'s location onto the line, took the menu
    from 4711 chars to 2796 and let the manifest ceiling come *down* after three
    successive raises.
    """
    lines: list[TypeLine] = []
    for s in ontology.schemas.values():
        line = TypeLine(name=s.name, when_to_use=s.when_to_use, location=s.placement.directory_hint())
        if detail:
            line.structure = TypeStructure(
                shape=s.effective_shape(),
                composition={child: format_cardinality(mn, mx) for child, (mn, mx, _rel) in s.composition().items()},
            )
        lines.append(line)
    return lines


@dataclass(frozen=True)
class Catalogue:
    """The menu joined to the counts: one row per file kind, and the kinds with nothing yet."""

    ontology: list[TypeLine]
    empty: list[str]


def catalogue_section(ontology: OntologyStore, graph: GraphReads, *, detail: bool = False) -> Catalogue:
    """:func:`ontology_section` with each row's entity count, inline items under their owner.

    One enumeration for the menu and the counts (06-orientation §4.3), so a kind cannot
    have a row and no count, or a count and no row: an inline kind (``employment``) is
    counted under the field that holds it, never as a row. Every registered kind keeps
    its row — a fresh vault routes by them — and the ones with no entity are also named
    in ``empty``.
    """
    counts: dict[str, int] = {}
    for n in graph.all_nodes():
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


def where_to_look_section(ontology: OntologyStore) -> list[WhereLine]:
    return [WhereLine(type=s.name, location=s.placement.directory_hint()) for s in ontology.schemas.values()]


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


def stats_section(graph: GraphReads) -> StatsSection:
    # Only kinds actually present (lean-stats-nonzero): counting straight off the nodes,
    # rather than seeding every registered kind at zero, is what drops the unused kinds.
    # A registered-but-unused kind is already in the `ontology` menu, so a `count: 0` row
    # is bytes without information — it was `stats`' whole L0 weight on a fresh vault.
    # `nodes_total` still counts every node.
    nodes = graph.all_nodes()
    counts: dict[str, int] = {}
    for n in nodes:
        counts[n.type] = counts.get(n.type, 0) + 1
    per_type = [TypeCount(type=k, count=c) for k, c in sorted(counts.items())]
    return StatsSection(nodes_total=len(nodes), per_type=per_type, broken_refs=len(graph.broken_refs()))


_SUGGEST_GUIDANCE_WITH_KERNEL = (
    "Draft prose that enriches (does not restate) the profile kernel using these signals, "
    "show it to the user, and on approval apply it with "
    'entity.update(type="profile", id="me", body=...). Never mutate the kernel silently.'
)
_SUGGEST_GUIDANCE_NO_KERNEL = (
    "There is no profile kernel yet. Offer to create one with "
    'entity.create(type="profile", id="me", ...) drafted from these signals; never create it silently.'
)


def profile_suggestion(
    layout: VaultLayout, graph: GraphReads, schemas: dict[str, EntityType], *, max_backlinks: int = 10, max_recent: int = 5
) -> ProfileSuggestResult:
    """Assemble the non-mutating profile-kernel-edit proposal packet (ADR 0016).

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
    edges = graph.backlinks(profile_uri)
    identity_backlinks: list[ProfileBacklink] = []
    for edge in edges[:max_backlinks]:
        node = graph.get_node(edge.source_uri)
        if node is not None:
            identity_backlinks.append(ProfileBacklink(type=node.type, id=node.id, title=node.title))

    # Recently-touched entities + the activity shape (per-type counts).
    nodes = graph.all_nodes()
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


def constitution_section(layout: VaultLayout, *, detail: bool = False) -> ConstitutionSection | None:
    """The ingestion-constitution spine for `intro` (ingestion-constitution).

    Returns the `global` rules + the non-`global` scope headings. The scoped bodies
    are the write-time slice (`ontology.describe`), deliberately not inlined here. An
    absent constitution file yields `None` (a missing constitution is not an error).
    """
    parsed = constitution_svc.read(layout.constitution_path)
    if parsed.is_empty:
        return None
    global_rules = parsed.global_body
    if global_rules is not None and not detail:
        global_rules = _truncate(global_rules, detail=detail)
    return ConstitutionSection(global_rules=global_rules, scopes=sorted(parsed.sections))


__all__ = [
    "Catalogue",
    "catalogue_section",
    "constitution_section",
    "copilot_section",
    "memory_section",
    "ontology_section",
    "profile_suggestion",
    "skills_section",
    "stats_section",
    "user_section",
    "where_to_look_section",
]
