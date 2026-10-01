"""A file, parsed into the domain entity — the file storage's one parse (ADR 0036).

The file carries everything in one frontmatter mapping; the entity does not. Parse splits
it: the author's keys become ``fields``, the server-owned keys (:data:`SERVER_OWNED`)
become ``meta`` or the entity's own ``type``/``id``, and ``parent`` comes from where the
file sits. A ``parent:`` key in the file is a copy of that placement and is dropped
(entity-is-fields-and-meta D2): two answers to one question would be free to disagree.

**Parent from disk, never from the graph.** For a pattern with ``{parent_path}``, the
container is the file directly in that folder that identifies as a container kind — the
rule the indexer's containment binding applies to the graph, applied to files, so a parse
depends on files only.

Reads are total: an unreadable timestamp becomes ``None``, a malformed attachment entry
is skipped, an unknown projection status is no projection. The raw values stay in the file.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from a2kay.core import version
from a2kay.core.entity import SERVER_OWNED, Entity, Meta, attachment_entries, parse_timestamp, projection_of
from a2kay.core.uri import URIError
from a2kay.services.files.identity import FileIdentity, identify

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.document import Document
    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI


def _identify(rel: str, doc: Document, schemas: Mapping[str, EntityType]) -> FileIdentity | None:
    try:
        return identify(rel, doc.frontmatter, schemas)
    except URIError:
        return None


def container_of(vault: Path, parent_path: str, schemas: Mapping[str, EntityType]) -> EntityURI | None:
    """The container entity whose file sits directly in ``parent_path``, or ``None``."""
    from a2kay.core import frontmatter_io  # noqa: PLC0415 — the walk's read, kept local to one use

    folder = vault / parent_path
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob("*.md")):
        rel = path.relative_to(vault).as_posix()
        try:
            doc = frontmatter_io.read(path)
        except (ValueError, OSError):
            continue
        found = _identify(rel, doc, schemas)
        if found is not None and schemas[found.type].placement.is_container:
            return found.uri
    return None


def parse(
    vault: Path,
    rel: str,
    doc: Document,
    schemas: Mapping[str, EntityType],
    containers: dict[str, EntityURI | None] | None = None,
) -> Entity | None:
    """The entity stored at ``rel`` as ``doc``, or ``None`` when no kind places a file there.

    ``containers`` caches folder → container across one walk, so a project's twenty
    children open its README once, not twenty times.
    """
    found = _identify(rel, doc, schemas)
    if found is None:
        return None
    fm = doc.frontmatter
    parent_path = found.captures.get("parent_path")
    parent: EntityURI | None = None
    if parent_path:
        cache = containers if containers is not None else {}
        if parent_path not in cache:
            cache[parent_path] = container_of(vault, parent_path, schemas)
        parent = cache[parent_path]
    meta = Meta(
        uri=str(found.uri),
        version=version.compute_version(doc),
        created=parse_timestamp(fm.get("created")),
        updated=parse_timestamp(fm.get("updated")),
        attachments=attachment_entries(fm.get("attachments")),
        projection=projection_of(fm.get("projection_status"), fm.get("projection")),
    )
    return Entity(
        type=found.type,
        id=found.id,
        parent=parent,
        fields={k: v for k, v in fm.items() if k not in SERVER_OWNED},
        body=doc.body,
        meta=meta,
        path=str(PurePosixPath(rel)),
        # Transitional (6.4): the file's own mapping, for the `frontmatter` property.
        frontmatter=fm,
    )


__all__ = ["container_of", "parse"]
