from __future__ import annotations

import asyncio
import contextlib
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

BIBLIOGRAPHY_NAMES = frozenset({"sources.md", "source-map.md", "references.md"})

_CITATION_HEADING = re.compile(r"^###\s+(?P<title>.+?)\s*$")
_SECTION_HEADING = re.compile(r"^##\s+(?!#)(?P<section>.+?)\s*$")
_FIELD = re.compile(r"^\s*[-*]\s+\*\*(?P<key>[^:*]+):?\*\*:?\s*(?P<value>.*?)\s*$")

_TRAILING_PAREN = re.compile(r"\s*\([^)]*\)\s*$")

_ID_HASH_CHARS = 8


@dataclass(frozen=True)
class Citation:
    """One `###` block from one bibliography file."""

    title: str
    owner_path: str
    source_path: str
    url: str | None = None
    section: str | None = None
    kind: str | None = None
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
        return hashlib.sha256(self.url.encode("utf-8")).hexdigest()[:_ID_HASH_CHARS]

    @property
    def slug(self) -> str:
        return slugify(self.title)

    @property
    def origin(self) -> str:
        return urlsplit(self.url).netloc.removeprefix("www.")


def normalize_url(raw: str) -> str:
    parts = urlsplit(raw.strip())
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host, path, parts.query, ""))


def is_usable_url(raw: str) -> bool:
    host = urlsplit(raw.strip()).netloc.lower()
    labels = host.split(".")
    return len(labels) >= 2 and all(any(ch.isalnum() for ch in label) for label in labels)


def _clean(value: str) -> str | None:
    text = value.strip().strip("*").strip()
    return text or None


def parse_bibliography(text: str, *, owner_path: str, source_path: str) -> list[Citation]:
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
    return sorted(p for p in vault_root.rglob("*.md") if p.name.lower() in BIBLIOGRAPHY_NAMES)


def _owner_of(path: Path, vault_root: Path) -> str:
    return str(path.parent.relative_to(vault_root))


def collect_citations(vault_root: Path) -> list[Citation]:
    found: list[Citation] = []
    for path in iter_bibliographies(vault_root):
        rel = str(path.relative_to(vault_root))
        doc = read_document(vault_root, rel)
        if doc is None:
            continue
        found.extend(
            parse_bibliography(
                doc.body,
                owner_path=_owner_of(path, vault_root),
                source_path=rel,
            ),
        )
    return found


def shared_citations(citations: list[Citation], *, min_owners: int = 2) -> list[SharedCitation]:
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
    return SourceFields(
        title=shared.title,
        url=shared.url,
        origin=shared.origin,
        date=next((c.reviewed for c in shared.citations if c.reviewed), None),
        note=next((c.relevance for c in shared.citations if c.relevance), None),
    ).model_dump(mode="json")


_JOB_NAME = "migrate"


def extract_shared_sources(layout: VaultLayout, say: Callable[[str], None], *, apply: bool = False, min_owners: int = 2) -> int:
    shared = shared_citations(collect_citations(layout.vault_root), min_owners=min_owners)
    if not shared:
        return 0
    if not apply:
        for entry in shared:
            say(f"would create source {entry.id} ({entry.title}), cited by {', '.join(entry.owners)}")
        say(f"{len(shared)} shared citation(s) found; run `a2kay migrate --extract-sources --apply` to create them")
        return 0
    from a2kay.app import build_components  # noqa: PLC0415

    created = 0
    with contextlib.closing(build_components(layout.instance, layout.vault_root, layout.config_root)) as components, as_job(_JOB_NAME):
        router = components.entity_router
        for entry in shared:
            held = components.graph.query_nodes(type_="source", where={"url": entry.url}, limit=1)
            if held:
                say(f"already a source: {held[0].anchor} holds {entry.url}")
                continue
            try:
                fields = to_fields(entry)
                title = str(fields.pop("title", "") or entry.id)
                made = asyncio.run(router.create(type_="source", title=title, fields=fields))
            except Exception as exc:  # noqa: BLE001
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
