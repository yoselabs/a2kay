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

from typing import TYPE_CHECKING

from a2kay.core import constitution as constitution_svc
from a2kay.core import frontmatter_io, vault_paths
from a2kay.core import uri as kay_uri
from a2kay.core.inbox import unlinked_inbox_files
from a2kay.core.schema import format_cardinality
from a2kay.services import sync as sync_svc
from a2kay.services.ontology_store import profile_kernel_path
from a2kay.wire.models import (
    ConstitutionSection,
    CopilotSection,
    EvidenceProposalLine,
    InboxFileLine,
    InboxSection,
    MemorySection,
    ProfileBacklink,
    ProfileStaleness,
    ProfileSuggestResult,
    RecentEntity,
    SkillLine,
    SkillsSection,
    StatsSection,
    SyncSection,
    TypeCount,
    TypeLine,
    TypeStructure,
    UserSection,
    VerificationSection,
    WhereLine,
)

_SYNC_NUDGE_THRESHOLD = 5

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphStore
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


def _is_stub(path: Path) -> bool:
    """A `*.distilled.md` is a stub if absent or carries no substantive body.

    Distilled overlays are regen targets (ADR 0016); until regen runs they are
    placeholders. We treat HTML-comment-only / near-empty bodies as stubs so the
    `user`/`memory` sections fall back to the hand-authored kernel.
    """
    if not path.exists():
        return True
    doc = frontmatter_io.read(path)
    body = doc.body
    # Drop HTML comments and whitespace; a stub has almost nothing left.
    stripped = body.replace("<!--", "").replace("-->", "")
    return len(stripped.strip()) < 20


# --- assemblers --------------------------------------------------------------


def copilot_section(layout: VaultLayout, *, detail: bool = False) -> CopilotSection:
    path = layout.prompt_path
    if not path.exists():
        return CopilotSection(text=None)
    return CopilotSection(text=_truncate(path.read_text(encoding="utf-8"), detail=detail))


def user_section(layout: VaultLayout, schemas: dict[str, EntityType], *, detail: bool = False) -> UserSection:
    """The identity kernel's body, preferring its regenerated overlay.

    Where the kernel lives is asked for, never spelled: `profile_kernel_path` reads the
    `profile` kind's own `file_pattern`, and falls back to the declared default on a vault
    whose pack does not register that kind.
    """
    rel = profile_kernel_path(schemas)
    kernel = layout.vault_root / rel
    distilled = layout.vault_root / vault_paths.derived_sibling(rel)
    if distilled.exists() and not _is_stub(distilled):
        doc = frontmatter_io.read(distilled)
        return UserSection(text=_truncate(doc.body, detail=detail), source=distilled.name)
    if kernel.exists():
        doc = frontmatter_io.read(kernel)
        return UserSection(text=_truncate(doc.body, detail=detail), source=kernel.name)
    return UserSection(text=None, source=None)


def memory_section(
    layout: VaultLayout,
    graph: GraphStore,
    *,
    max_entities: int = 5,
    detail: bool = False,
) -> MemorySection:
    nodes = graph.all_nodes()
    ranked = sorted(nodes, key=lambda n: _path_mtime(layout.vault_root, n.path), reverse=True)
    shown = ranked[:max_entities]
    recent = [RecentEntity(type=n.type, id=n.id, title=n.title, path=n.path) for n in shown]

    context = None
    context_path = layout.context_distilled_path
    if context_path.exists() and not _is_stub(context_path):
        context = _truncate(frontmatter_io.read(context_path).body, detail=detail)

    return MemorySection(recent=recent, recent_shown=len(recent), recent_total=len(nodes), context=context)


def skills_section(layout: VaultLayout, *, max_entities: int = 5) -> SkillsSection:
    skills_dir = layout.skills_dir
    if not skills_dir.exists():
        return SkillsSection(skills=[])
    lines: list[SkillLine] = []
    for sub in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
        skill_md = sub / "SKILL.md"
        description = None
        if skill_md.exists():
            fm = frontmatter_io.read(skill_md).frontmatter
            raw = fm.get("description")
            description = str(raw) if raw is not None else None
        lines.append(SkillLine(name=sub.name, description=description))
    return SkillsSection(skills=lines[:max_entities])


def ontology_section(ontology: OntologyStore, *, detail: bool = False) -> list[TypeLine]:
    """The routing menu: which kind to reach for, and where its files live.

    Tiered (lean-l0-ontology D1). L0 carries name + trigger + location — the whole of
    what choosing a kind needs. L1 adds the write-time structure (`shape`,
    `required_relations`, `composition`), which otherwise belongs to
    `ontology.describe` at the moment an entity is actually being shaped.

    This split, plus folding `where_to_look`'s location onto the line, took the menu
    from 4711 chars to 2796 and let the manifest ceiling come *down* after three
    successive raises.
    """
    lines: list[TypeLine] = []
    for s in ontology.schemas.values():
        line = TypeLine(name=s.name, when_to_use=s.when_to_use, location=_location_from_pattern(s.file_pattern))
        if detail:
            line.structure = TypeStructure(
                shape=s.effective_shape(),
                required_relations=len(s.required_relations),
                composition={child: format_cardinality(mn, mx) for child, (mn, mx, _rel) in s.composition().items()},
            )
        lines.append(line)
    return lines


def where_to_look_section(ontology: OntologyStore) -> list[WhereLine]:
    return [WhereLine(type=s.name, location=_location_from_pattern(s.file_pattern)) for s in ontology.schemas.values()]


def inbox_section(layout: VaultLayout, *, max_entities: int = 5) -> InboxSection:
    """Files adopted from the drop folder that still need classifying.

    Reports ``shown``/``total`` like the other list sections, so a truncated L0
    manifest still tells the agent that more is waiting.
    """
    files = unlinked_inbox_files(layout.vault_root)
    shown = files[:max_entities]
    lines = [
        InboxFileLine(id=f.id, title=f.title, path=f.path, media_type=f.media_type, adopted_at=f.adopted_at, origin_path=f.origin_path)
        for f in shown
    ]
    return InboxSection(files=lines, shown=len(lines), total=len(files))


def verification_section(graph: GraphStore, *, max_entities: int = 5, detail: bool = False) -> VerificationSection:
    """Matched evidence awaiting a human decision (evidence-verification D4).

    A triage queue like :func:`inbox_section`, but **tiered**, and that difference
    is forced by arithmetic rather than taste: a proposal line carries two full
    ``kay://`` uris plus the statement text, ~180 chars, and five of them would
    blow the L0 ceiling on their own. So L0 reports the count — enough to prompt
    ("2 statements have proposed evidence; want to review?") — and L1
    (``detail=True``) lists them. The operator's full queue lives on
    ``admin.list_evidence_proposals``, which has no budget to keep.
    """
    total = graph.proposals.pending_count()
    if not detail:
        return VerificationSection(shown=0, total=total)
    lines = [
        EvidenceProposalLine(
            statement_uri=p.statement_uri,
            statement=p.statement_content,
            subject_uri=p.subject_uri,
            evidence_uri=p.evidence_uri,
            reason=p.reason,
        )
        for p in graph.proposals.pending(limit=max_entities)
    ]
    return VerificationSection(proposals=lines, shown=len(lines), total=total)


def stats_section(graph: GraphStore) -> StatsSection:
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


def _location_from_pattern(file_pattern: str) -> str:
    """Reduce a file_pattern to a human "where" hint.

    e.g. ``Projects/{id}/README.md`` → ``Projects/`` ; a flat
    ``Notes/{slug}.md`` → ``Notes/``. Falls back to the pattern itself.
    """
    head = file_pattern.split("{", 1)[0].rstrip("/")
    return f"{head}/" if head else file_pattern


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
    layout: VaultLayout, graph: GraphStore, schemas: dict[str, EntityType], *, max_backlinks: int = 10, max_recent: int = 5
) -> ProfileSuggestResult:
    """Assemble the non-mutating profile-kernel-edit proposal packet (ADR 0016).

    Deterministic (no LLM): the current full kernel body plus identity signals —
    backlinks projecting identity, recently-touched entities, per-type counts, and
    a staleness read. The agent drafts the edit and applies it via ``entity.update``;
    this never mutates the kernel. Degrades cleanly when the kernel is absent.
    """
    kernel_rel = profile_kernel_path(schemas)
    kernel = layout.vault_root / kernel_rel
    has_kernel = kernel.exists() and bool(frontmatter_io.read(kernel).body.strip())
    current_kernel = frontmatter_io.read(kernel).body if has_kernel else None

    # Backlinks to the profile = the entities projecting the user's identity.
    profile_uri = str(kay_uri.build("profile", "me"))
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


def sync_section(layout: VaultLayout) -> SyncSection:
    """Vault git sync health (a2kay-sync), local/fast — no network probe.

    A non-repo vault is reported as ``tracked=False``, never an error. Sets a
    ``nudge`` when changes have accreted past a threshold, are behind the remote,
    or a merge is conflict-paused, so the agent can prompt the user to synchronize.
    """
    vault = layout.vault_root
    mode = sync_svc.current_mode()
    if not sync_svc.is_repo(vault):
        return SyncSection(tracked=False, mode=mode)
    st = sync_svc.sync_status(vault)
    ready = sync_svc.readiness(vault, check_push=False)
    nudge = None
    if st["conflict_paused"]:
        nudge = "a merge is paused by an unresolved conflict — resolve the conflicted nodes, then synchronize"
    elif st["behind"] > 0:
        nudge = f"{st['behind']} commit(s) behind the remote — run synchronize to catch up"
    elif st["changed_files"] >= _SYNC_NUDGE_THRESHOLD:
        nudge = f"{st['changed_files']} uncommitted changes — consider running synchronize"
    return SyncSection(
        tracked=True,
        branch=st["branch"],
        clean=st["clean"],
        changed=st["changed_files"],
        ahead=st["ahead"],
        behind=st["behind"],
        mode=mode,
        conflict_paused=st["conflict_paused"],
        identity_configured=bool(ready["identity"]),
        remote_configured=bool(ready["remote"]),
        nudge=nudge,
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
    "constitution_section",
    "copilot_section",
    "memory_section",
    "ontology_section",
    "profile_suggestion",
    "skills_section",
    "stats_section",
    "sync_section",
    "user_section",
    "where_to_look_section",
]
