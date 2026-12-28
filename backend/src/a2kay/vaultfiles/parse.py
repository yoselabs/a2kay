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
is skipped. The raw values stay in the file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import version
from a2kay.core.entity import SERVER_OWNED, Entity, Meta, attachment_entries, parse_timestamp
from a2kay.core.link import parse_link_fields
from a2kay.core.schema.coerce import str_seq
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.vaultfiles.identity import FileIdentity, identify

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from a2kay.core.files.document import Document
    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.core.vault_placement import VaultPlacement


def _identify(rel: str, doc: Document, schemas: Mapping[str, EntityType]) -> FileIdentity | None:
    try:
        return identify(rel, doc.frontmatter, schemas)
    except InvalidArgumentError:
        return None


def _candidates(folder: Path, containers: list[VaultPlacement]) -> list[Path]:
    """The ``.md`` files of ``folder`` a container kind could be, in the order they are tried.

    A container kind's pattern usually names its file (``…/README.md``): then that file is the only
    candidate, and a folder of five hundred items is not listed, let alone matched, for each of them.
    A kind whose file name carries a placeholder leaves the whole listing to the pattern match.
    """
    names: set[str] = set()
    for placement in containers:
        for pattern in placement.patterns():
            name = pattern.rpartition("/")[2]
            if "{" in name:
                return sorted(folder.glob("*.md"))
            if name.endswith(".md"):
                names.add(name)
    return [path for name in sorted(names) if (path := folder / name).is_file()]


def container_of(
    vault: Path, parent_path: str, schemas: Mapping[str, EntityType], read: Callable[[str], Document | None] | None = None
) -> EntityURI | None:
    """The container entity whose file sits directly in ``parent_path``, or ``None``.

    ``read`` opens a file by vault-relative path (``None`` when it cannot be read): a batch that has read the
    container's file already hands that read back, so the file is parsed once.
    """
    from a2kay.core.files import frontmatter_io  # noqa: PLC0415 — the walk's read, kept local to one use

    folder = vault / parent_path
    if not folder.is_dir():
        return None
    containers = [schema.placement for schema in schemas.values() if schema.placement.is_container]
    for path in _candidates(folder, containers):
        rel = path.relative_to(vault).as_posix()
        # Identification only ever answers a kind whose pattern matches the path, so a file no container
        # kind could place is not opened: a list's items share its folder and sort before its README,
        # and each used to open all of its siblings to find it.
        if not any(placement.match(rel) is not None for placement in containers):
            continue
        if read is not None:
            doc = read(rel)
        else:
            try:
                doc = frontmatter_io.read(path)
            except (ValueError, OSError):
                continue
        if doc is None:
            continue
        found = _identify(rel, doc, schemas)
        if found is not None and schemas[found.type].placement.is_container:
            return found.uri
    return None


def fields_of(doc: Document, schemas: Mapping[str, EntityType], type_: str) -> dict[str, object]:
    """The author's keys of ``doc``, each link field value read as a ``Link`` (links-as-values D1).

    The one place a stored link field is parsed: everything above the file storage sees
    ``Link``, never ``[[…]]``.
    """
    fields = {k: v for k, v in doc.frontmatter.items() if k not in SERVER_OWNED}
    schema = schemas.get(type_)
    return parse_link_fields(schema.fields, fields, schemas.keys()) if schema is not None else fields


def unwritten(type_: str, doc: Document, schemas: Mapping[str, EntityType], parent: EntityURI | None = None) -> Entity:
    """A composed or patched document as the entity it will be — what a write validates.

    No address yet, no meta: the store validates before it writes. ``parent`` is where the write puts it, for
    a rule that reads what the entity sits under.
    """
    return Entity(type=type_, parent=parent, fields=fields_of(doc, schemas, type_), body=doc.body)


def parse(
    vault: Path,
    rel: str,
    doc: Document,
    schemas: Mapping[str, EntityType],
    containers: dict[str, EntityURI | None] | None = None,
    *,
    read: Callable[[str], Document | None] | None = None,
) -> Entity | None:
    """The entity stored at ``rel`` as ``doc``, or ``None`` when no kind places a file there.

    ``containers`` caches folder → container across one walk, so a project's twenty
    children open its README once, not twenty times; ``read`` is how a container's file is opened (see :func:`container_of`).
    """
    found = _identify(rel, doc, schemas)
    if found is None:
        return None
    return _entity(vault, found.uri, found.captures.get("parent_path"), doc, schemas, containers=containers, read=read)


def parse_as(vault: Path, rel: str, doc: Document, schemas: Mapping[str, EntityType], ref: EntityURI) -> Entity:
    """The file at ``rel`` as the entity ``ref`` — for the store, which already knows what
    it asked for. A hand edit that confuses identification still reads as that entity."""
    found = _identify(rel, doc, schemas)
    captures = found.captures if found is not None and found.type == ref.type else {}
    return _entity(vault, ref, captures.get("parent_path"), doc, schemas, containers=None)


def _entity(
    vault: Path,
    ref: EntityURI,
    parent_path: str | None,
    doc: Document,
    schemas: Mapping[str, EntityType],
    *,
    containers: dict[str, EntityURI | None] | None,
    read: Callable[[str], Document | None] | None = None,
) -> Entity:
    fm = doc.frontmatter
    parent: EntityURI | None = None
    if parent_path:
        cache = containers if containers is not None else {}
        if parent_path not in cache:
            cache[parent_path] = container_of(vault, parent_path, schemas, read)
        parent = cache[parent_path]
    meta = Meta(
        uri=str(ref),
        version=version.compute_version(doc),
        created=parse_timestamp(fm.get("created")),
        updated=parse_timestamp(fm.get("updated")),
        attachments=attachment_entries(fm.get("attachments")),
        aspects=list(str_seq(fm.get("aspects"))),
    )
    return Entity(
        type=ref.type,
        id=ref.id,
        parent=parent,
        fields=fields_of(doc, schemas, ref.type),
        body=doc.body,
        meta=meta,
    )


__all__ = ["container_of", "fields_of", "parse", "parse_as", "unwritten"]
