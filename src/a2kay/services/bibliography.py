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

The migration survey (`openspec/changes/migrate-researches-projects/design.md`)
measured what extracting these is actually worth: **651 of 687 URL-carrying citations
are cited exactly once**. So this module deliberately does *not* offer "extract every
citation" — that would create ~687 entities to de-duplicate 36, which is precisely the
noise the kernel constitution's `strength` scope tells authors not to make.

What it offers is :func:`shared_citations`: the citations more than one owner cites.
Those are the ones where a shared `source` entity earns its keep, because the second
citer is what makes it a thing worth finding again rather than a line in one
bibliography.

Pure and read-only — parsing and grouping, no writes and no entity creation. The job
that consumes this owns the writing, and defaults to a dry run.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit, urlunsplit

from lean_wire import prune_dict
from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

if TYPE_CHECKING:
    from pathlib import Path

# The filenames that hold bibliographies. Matched case-insensitively on the whole
# name: a `sources/` *directory* or a `data-sources.md` note is not a bibliography.
BIBLIOGRAPHY_NAMES = frozenset({"sources.md", "source-map.md", "references.md"})

_CITATION_HEADING = re.compile(r"^###\s+(?P<title>.+?)\s*$")
_SECTION_HEADING = re.compile(r"^##\s+(?!#)(?P<section>.+?)\s*$")
_FIELD = re.compile(r"^\s*[-*]\s+\*\*(?P<key>[^:*]+):?\*\*:?\s*(?P<value>.*?)\s*$")

# `- **Date reviewed:** 2026-03-03 (R020)` — the parenthetical is a cross-reference
# the author added by hand, not part of the date.
_TRAILING_PAREN = re.compile(r"\s*\([^)]*\)\s*$")

_SLUG_MAX = 48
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


def slugify(text: str) -> str:
    """Lowercase, hyphenated, ASCII-ish — the vault's filename convention."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (cleaned[:_SLUG_MAX].rstrip("-") or "untitled").strip("-")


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
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue  # an unreadable bibliography is a vault-repair concern, not ours
        found.extend(
            parse_bibliography(
                text,
                owner_path=_owner_of(path, vault_root),
                source_path=str(path.relative_to(vault_root)),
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


class SourceFrontmatter(BaseModel):
    """The `source` entity frontmatter proposed for a shared citation.

    `strength` is deliberately absent so the kind's `default_strength: corroborated`
    applies — a bibliography entry is a citation, and claiming `documented` would
    assert the vault holds the primary record, which it does not.
    """

    title: str
    url: str
    origin: str
    date: str | None = None
    note: str | None = None

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return prune_dict(handler(self))


def to_frontmatter(shared: SharedCitation) -> dict[str, Any]:
    """Propose one `source` entity's frontmatter from a citation seen in several places.

    `date` and `note` are the FIRST citation in the group that supplied one — the
    same URL cited five times is usually annotated once.
    """
    return SourceFrontmatter(
        title=shared.title,
        url=shared.url,
        origin=shared.origin,
        date=next((c.reviewed for c in shared.citations if c.reviewed), None),
        note=next((c.relevance for c in shared.citations if c.relevance), None),
    ).model_dump(mode="json")


__all__ = [
    "BIBLIOGRAPHY_NAMES",
    "Citation",
    "SharedCitation",
    "SourceFrontmatter",
    "collect_citations",
    "is_usable_url",
    "iter_bibliographies",
    "normalize_url",
    "parse_bibliography",
    "shared_citations",
    "slugify",
    "to_frontmatter",
]
