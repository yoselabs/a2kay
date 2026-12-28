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
    from a2kay.core.files import frontmatter_io  # noqa: PLC0415

    folder = vault / parent_path
    if not folder.is_dir():
        return None
    containers = [schema.placement for schema in schemas.values() if schema.placement.is_container]
    for path in _candidates(folder, containers):
        rel = path.relative_to(vault).as_posix()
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
    fields = {k: v for k, v in doc.frontmatter.items() if k not in SERVER_OWNED}
    schema = schemas.get(type_)
    return parse_link_fields(schema.fields, fields, schemas.keys()) if schema is not None else fields


def unwritten(type_: str, doc: Document, schemas: Mapping[str, EntityType], parent: EntityURI | None = None) -> Entity:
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
    found = _identify(rel, doc, schemas)
    if found is None:
        return None
    return _entity(vault, found.uri, found.captures.get("parent_path"), doc, schemas, containers=containers, read=read)


def parse_as(vault: Path, rel: str, doc: Document, schemas: Mapping[str, EntityType], ref: EntityURI) -> Entity:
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
