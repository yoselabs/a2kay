from __future__ import annotations

import re
from typing import TYPE_CHECKING

from a2kay.core import uri as kay_uri
from a2kay.core.schema.coerce import str_seq
from a2kay.core.sensitivity import rank
from a2kay.core.vault import constitution as constitution_svc
from a2kay.core.vault.layout import PROMPT_STUB
from a2kay.services.files.placement import profile_kernel_path
from a2kay.vaultfiles.walk import read_document
from a2kay.wire.models import (
    ConstitutionSection,
    CopilotSection,
    ProfileBacklink,
    ProfileStaleness,
    ProfileSuggestResult,
    RecentEntity,
    RefTitle,
    TypeCount,
    UserSection,
)

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.graph.store import GraphReads

_L0_PROSE_CHARS = 600


_BLOCK = re.compile(r"\n\s*\n|\n(?=(?:[-*+]|\d+[.)])\s)")
_SENTENCE_END = re.compile(r"[.!?](?=\s)")


def truncate(text: str, *, detail: bool) -> str:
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


def path_mtime(vault_root: Path, rel_path: str | None) -> float:
    if not rel_path:
        return 0.0
    try:
        return (vault_root / rel_path).stat().st_mtime
    except OSError:
        return 0.0


def document_body(vault: Path, rel: str) -> str | None:
    doc = read_document(vault, rel)
    return doc.body if doc is not None else None


def copilot_section(layout: VaultLayout, *, detail: bool = False) -> CopilotSection:
    path = layout.prompt_path
    if not path.exists():
        return CopilotSection(text=None)
    text = constitution_svc.without_comments(path.read_text(encoding="utf-8")).strip()
    if not text or text == constitution_svc.without_comments(PROMPT_STUB).strip():
        return CopilotSection(text=None)
    return CopilotSection(text=truncate(text, detail=detail))


_FIX_MISSING = (
    "No owner profile. Ask the owner, then create one: "
    'create(type="profile", id="me", title=<their name>, fields={"aliases": [...]}). '
    "Never create it silently."
)
_FIX_FALLBACK = (
    "No owner profile; `person` is the self-tagged person, shown by ref and title only. "
    'Ask the owner, then create one: create(type="profile", id="me", title=<their name>).'
)


PROFILE_GUIDE = (
    "Keep the profile body short: pointers to standing docs and one-line rules, not content. "
    "Long preferences belong in a doc linked from here."
)


STANDING_DOCS_MAX = 8


def _standing_docs(graph: GraphReads | None, visibility: Visibility) -> tuple[list[RefTitle] | None, int | None]:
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
    vault = layout.vault_root
    kernel = profile_kernel_path(schemas)
    doc = read_document(vault, kernel)
    level = doc.frontmatter.get("sensitivity") if doc is not None else None
    if doc is not None and not visibility.admits(rank(level if isinstance(level, str) else None)):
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
            text=truncate(doc.body or "", detail=detail) or None,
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
    found = graph.query_nodes(type_="person", where={"tags": "self"}, limit=2)
    if len(found) != 1 or not visibility.admits(found[0].sensitivity_eff):
        return None
    return RefTitle(ref=f"{found[0].type}/{found[0].id}", title=found[0].title)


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
    kernel_rel = profile_kernel_path(schemas)
    kernel_body = document_body(layout.vault_root, kernel_rel)
    has_kernel = bool(kernel_body and kernel_body.strip())
    current_kernel = kernel_body if has_kernel else None

    profile_uri = str(kay_uri.ref("profile", "me"))
    levels = graph.levels([e.source_uri for e in graph.backlinks(profile_uri)])
    edges = [e for e in graph.backlinks(profile_uri) if visibility.admits(levels.get(e.source_uri, 0))]
    identity_backlinks: list[ProfileBacklink] = []
    for edge in edges[:max_backlinks]:
        node = graph.get_node(edge.source_uri)
        if node is not None:
            identity_backlinks.append(ProfileBacklink(type=node.type, id=node.id, title=node.title))

    nodes = graph.all_nodes(visibility=visibility)
    ranked = sorted(nodes, key=lambda n: path_mtime(layout.vault_root, n.path), reverse=True)
    recent = [RecentEntity(type=n.type, id=n.id, title=n.title, path=n.path) for n in ranked[:max_recent]]
    counts: dict[str, int] = {}
    for n in nodes:
        counts[n.type] = counts.get(n.type, 0) + 1
    type_counts = [TypeCount(type=k, count=c) for k, c in sorted(counts.items())]

    kernel_mtime = path_mtime(layout.vault_root, kernel_rel)
    touched_since = sum(1 for n in nodes if path_mtime(layout.vault_root, n.path) > kernel_mtime)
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
    shipped = constitution_svc.plugin_rules(plugins)
    own = constitution_svc.read(layout.constitution_path)
    if shipped.global_body is None and own.global_body is None:
        return None
    return ConstitutionSection(
        plugin_rules=truncate(shipped.global_body, detail=detail) if shipped.global_body is not None else None,
        vault_rules=truncate(own.global_body, detail=detail) if own.global_body is not None else None,
    )
