"""Parse hand-written bibliography files and find the citations worth extracting.

The K vault accreted 61 bibliography files (`sources.md`, `source-map.md`,
`references.md`) holding ~1070 citations in a regular hand-authored shape::

    ## Anthropic Official

    ### Writing effective tools for AI agents
    - **URL:** https://www.anthropic.com/engineering/writing-tools-for-agents
    - **Date reviewed:** 2026-03-03 (R020)
    - **Type:** article
    - **Published:** 2025-09
    - **Relevance:** Tool naming, description, parameter design.

The migration survey
measured what extracting these is actually worth: **651 of 687 URL-carrying citations
are cited exactly once**. So this module deliberately does *not* offer "extract every
citation" — that would create ~687 entities to de-duplicate 36, which is precisely the
noise the kernel constitution's `strength` scope tells authors not to make.

What it offers is :func:`shared_citations`: the citations more than one owner cites.
Those are the ones where a shared `source` entity earns its keep, because the second
citer is what makes it a thing worth finding again rather than a line in one
bibliography.

The parsing and grouping are pure and read-only. :func:`extract_shared_sources` is the
migration step that consumes them (``a2kay migrate --extract-sources``): it reports what it
would create and writes nothing until ``apply`` is set.

It is a conversion of old content, so it lives here and not in core (constitution article 11):
a fresh vault has no hand-written bibliographies to convert. It never edits a bibliography
(the prose stays as authored; entities are only added beside it) and never deletes or merges
a ``source`` (an id collision means the citation was already promoted).
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urlsplit, urlunsplit

from lean_wire import prune_dict
from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

from a2kay.core.calls.call_context import as_job
from a2kay.core.vault.slug import slugify
from a2kay.vaultfiles.walk import read_document

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

# The filenames that hold bibliographies. Matched case-insensitively on the whole
# name: a `sources/` *directory* or a `data-sources.md` note is not a bibliography.
BIBLIOGRAPHY_NAMES = frozenset({"sources.md", "source-map.md", "references.md"})

_CITATION_HEADING = re.compile(r"^###\s+(?P<title>.+?)\s*$")
_SECTION_HEADING = re.compile(r"^##\s+(?!#)(?P<section>.+?)\s*$")
_FIELD = re.compile(r"^\s*[-*]\s+\*\*(?P<key>[^:*]+):?\*\*:?\s*(?P<value>.*?)\s*$")

# `- **Date reviewed:** 2026-03-03 (R020)` — the parenthetical is a cross-reference
# the author added by hand, not part of the date.
_TRAILING_PAREN = re.compile(r"\s*\([^)]*\)\s*$")

_ID_HASH_CHARS = 8


@dataclass(frozen=True)
class Citation:
    """One `###` block from one bibliography file."""

    title: str
    owner_path: str  # vault-relative folder that owns the bibliography
    source_path: str  # vault-relative bibliography file it was read from
    url: str | None = None
    section: str | None = None
    kind: str | None = None  # the author's `Type:` (article / paper / documentation)
    published: str | None = None
    reviewed: str | None = None
    relevance: str | None = None


@dataclass(frozen=True)
class SharedCitation:
    """A URL cited by more than one owner — a `source` entity that earns its keep."""

    url: str
    title: str
    owners: tuple[str, ...]
    citations: tuple[Citation, ...]

    @property
    def id(self) -> str:
        """A stable, content-addressed id: the first hex of the normalized URL.

        Keyed on the URL rather than a counter so re-running the extraction is
        idempotent — the same citation yields the same entity, whatever order the
        vault is walked in and whatever landed before it.
        """
        return hashlib.sha256(self.url.encode("utf-8")).hexdigest()[:_ID_HASH_CHARS]

    @property
    def slug(self) -> str:
        return slugify(self.title)

    @property
    def origin(self) -> str:
        """The citation's host, which is what `source.origin` means in practice."""
        return urlsplit(self.url).netloc.removeprefix("www.")


def normalize_url(raw: str) -> str:
    """Fold the cosmetic differences that would split one citation into two.

    Lowercases scheme and host, drops a `www.` prefix and a trailing slash, and
    discards the fragment. Deliberately keeps the query string: for many sources
    (an arXiv `?v=`, a docs page `?section=`) it is part of the identity, and
    over-normalizing would merge citations the author kept distinct.
    """
    parts = urlsplit(raw.strip())
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host, path, parts.query, ""))


def is_usable_url(raw: str) -> bool:
    """Whether a `- **URL:**` value names a real host rather than a placeholder.

    Real bibliographies carry unfilled template stubs — three in the K vault hold a
    literal ``### Source Title`` / ``- **URL:** https://...`` that was never replaced.
    Parsed naively those become the *most*-cited citation in the vault, because the
    same stub appears in several researches, and the extraction would promote a
    placeholder to a shared `source`.

    The test is structural, not a blocklist: a usable host has at least two
    dot-separated labels and every label carries an alphanumeric character. ``...``
    fails on empty labels; ``localhost`` fails on having one.
    """
    host = urlsplit(raw.strip()).netloc.lower()
    labels = host.split(".")
    return len(labels) >= 2 and all(any(ch.isalnum() for ch in label) for label in labels)


def _clean(value: str) -> str | None:
    text = value.strip().strip("*").strip()
    return text or None


def parse_bibliography(text: str, *, owner_path: str, source_path: str) -> list[Citation]:
    """Every `###` citation block in one bibliography file.

    Tolerant by design: these are hand-written over three years, so a block missing
    a `URL:` or carrying keys this never saw is kept, not dropped. Only the title is
    required — it is the `###` heading that defines the block at all.
    """
    citations: list[Citation] = []
    section: str | None = None
    title: str | None = None
    fields: dict[str, str] = {}

    def flush() -> None:
        if title is None:
            return
        raw_url = fields.get("url")
        url = raw_url if raw_url and is_usable_url(raw_url) else None
        citations.append(
            Citation(
                title=title,
                owner_path=owner_path,
                source_path=source_path,
                url=normalize_url(url) if url else None,
                section=section,
                kind=_clean(fields.get("type", "")),
                published=_clean(fields.get("published", "")),
                reviewed=_clean(_TRAILING_PAREN.sub("", fields.get("date reviewed", ""))),
                relevance=_clean(fields.get("relevance", "")),
            ),
        )

    for line in text.splitlines():
        heading = _CITATION_HEADING.match(line)
        if heading:
            flush()
            title = heading.group("title").strip()
            fields = {}
            continue
        sec = _SECTION_HEADING.match(line)
        if sec:
            flush()
            title = None
            fields = {}
            section = sec.group("section").strip()
            continue
        field = _FIELD.match(line)
        if field and title is not None:
            fields[field.group("key").strip().lower()] = field.group("value")
    flush()
    return citations


def iter_bibliographies(vault_root: Path) -> list[Path]:
    """Every bibliography file in the vault, sorted for a stable walk."""
    return sorted(p for p in vault_root.rglob("*.md") if p.name.lower() in BIBLIOGRAPHY_NAMES)


def _owner_of(path: Path, vault_root: Path) -> str:
    """The folder that owns a bibliography — its parent, vault-relative.

    A bibliography belongs to the research or project whose folder it sits in; that
    folder is what "cited by more than one owner" counts.
    """
    return str(path.parent.relative_to(vault_root))


def collect_citations(vault_root: Path) -> list[Citation]:
    """Parse every bibliography in the vault. Read-only."""
    found: list[Citation] = []
    for path in iter_bibliographies(vault_root):
        rel = str(path.relative_to(vault_root))
        doc = read_document(vault_root, rel)
        if doc is None:
            continue  # an unreadable bibliography is a vault-repair concern, not ours
        found.extend(
            parse_bibliography(
                doc.body,
                owner_path=_owner_of(path, vault_root),
                source_path=rel,
            ),
        )
    return found


def shared_citations(citations: list[Citation], *, min_owners: int = 2) -> list[SharedCitation]:
    """Citations whose URL is cited by at least ``min_owners`` distinct owners.

    The whole point of the extraction: a URL two researches both lean on is a thing
    worth finding again, and a shared entity is where its `basis` can accrue. One
    cited once is a line in one bibliography and should stay there.

    Two bibliographies in the *same* folder count as one owner — a research that
    split its citations across `sources.md` and `references.md` has not corroborated
    anything. Ordered most-cited first, then by URL, so the output is stable and the
    review starts where the payoff is biggest.
    """
    by_url: dict[str, list[Citation]] = {}
    for c in citations:
        if c.url:
            by_url.setdefault(c.url, []).append(c)

    shared: list[SharedCitation] = []
    for url, group in by_url.items():
        owners = sorted({c.owner_path for c in group})
        if len(owners) < min_owners:
            continue
        shared.append(
            SharedCitation(
                url=url,
                # The longest title is reliably the most descriptive: hand-written
                # bibliographies abbreviate on re-cite ("MCP spec" the second time).
                title=max((c.title for c in group), key=len),
                owners=tuple(owners),
                citations=tuple(group),
            ),
        )
    shared.sort(key=lambda s: (-len(s.owners), s.url))
    return shared


class SourceFields(BaseModel):
    """The `source` entity's fields proposed for a shared citation.

    `strength` is deliberately absent so the kind's `strength` default (`corroborated`)
    applies — a bibliography entry is a citation, and claiming `documented` would
    assert the vault holds the primary record, which it does not.
    """

    title: str
    url: str
    origin: str
    date: str | None = None
    note: str | None = None

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        return prune_dict(handler(self))


def to_fields(shared: SharedCitation) -> dict[str, object]:
    """Propose one `source` entity's fields from a citation seen in several places.

    `date` and `note` are the FIRST citation in the group that supplied one — the
    same URL cited five times is usually annotated once.
    """
    return SourceFields(
        title=shared.title,
        url=shared.url,
        origin=shared.origin,
        date=next((c.reviewed for c in shared.citations if c.reviewed), None),
        note=next((c.relevance for c in shared.citations if c.relevance), None),
    ).model_dump(mode="json")


_JOB_NAME = "migrate"


def extract_shared_sources(layout: VaultLayout, say: Callable[[str], None], *, apply: bool = False, min_owners: int = 2) -> int:
    """Report (or, under ``apply``, create) a ``source`` entity for each citation ``min_owners`` or more owners cite.

    Returns how many entities it created (0 on a dry run, and for a citation already promoted: a
    source that holds its url is said and left alone). The id is the kind's to mint — a source is
    named by what its ``id.type`` says, never by the citation's digest (a2kay-6x01.10). One bad
    citation is said and skipped, not fatal.
    """
    shared = shared_citations(collect_citations(layout.vault_root), min_owners=min_owners)
    if not shared:
        return 0
    if not apply:
        for entry in shared:
            say(f"would create source {entry.id} ({entry.title}), cited by {', '.join(entry.owners)}")
        say(f"{len(shared)} shared citation(s) found; run `a2kay migrate --extract-sources --apply` to create them")
        return 0
    from a2kay.app import build_components  # noqa: PLC0415 — lazy: only this step opens the stores

    components = build_components(layout.instance, layout.vault_root, layout.config_root)
    router = components.entity_router
    created = 0
    with as_job(_JOB_NAME):
        for entry in shared:
            held = components.graph.query_nodes(type_="source", where={"url": entry.url}, limit=1)
            if held:
                say(f"already a source: {held[0].anchor} holds {entry.url}")
                continue
            try:
                fields = to_fields(entry)
                title = str(fields.pop("title", "") or entry.id)
                made = asyncio.run(router.create(type_="source", title=title, fields=fields))
            except Exception as exc:  # noqa: BLE001 — one bad citation must not abort the run
                say(f"could not create source {entry.id}: {exc}")
            else:
                created += int(made.changed)
    say(f"created {created} source(s) from {len(shared)} shared citation(s)")
    return created


__all__ = [
    "BIBLIOGRAPHY_NAMES",
    "Citation",
    "SharedCitation",
    "SourceFields",
    "collect_citations",
    "extract_shared_sources",
    "is_usable_url",
    "iter_bibliographies",
    "normalize_url",
    "parse_bibliography",
    "shared_citations",
    "to_fields",
]
