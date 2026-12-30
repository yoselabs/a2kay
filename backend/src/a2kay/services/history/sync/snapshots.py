from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import git_porcelain as git
from any_markdown import Markdown

from a2kay.core.entity import AttachmentEntry, Entity
from a2kay.core.link import Link, iter_links, parse_link_fields
from a2kay.core.record_merge import Record
from a2kay.core.uri import node_keys, resolution_key
from a2kay.core.vault.attachments import attachments_dir, safe_attachment_name
from a2kay.core.vault.vault_paths import is_indexable
from a2kay.services.git_blobs import Blobs
from a2kay.services.ontology_store import OntologyStore
from a2kay.vaultfiles import documents
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.services.files.renumber import FileContent
    from a2kay.services.validation import ValidationService
    from a2kay.vaultfiles.identity import FileIdentity


def snapshot(vault: Path, revision: str, ambient: Mapping[str, str]) -> dict[str, bytes]:
    reader = git.RealRepo(vault, ambient=ambient)
    tree = reader.tree(revision)
    if tree is None:
        msg = f"cannot read merge tree {revision}"
        raise ValueError(msg)
    with Blobs(vault, ambient) as blobs:
        return {
            path: data for path, (mode, oid) in tree.files.items() if mode in {"100644", "100755"} and (data := blobs.read(oid)) is not None
        }


def decoded(data: bytes | None) -> FileContent:
    if data is None:
        return None
    if b"\0" in data:
        return data
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data


def encoded(value: FileContent) -> bytes | None:
    return value.encode("utf-8") if isinstance(value, str) else value


def ontology(files: Mapping[str, bytes]) -> OntologyStore:
    with TemporaryDirectory(prefix="a2kay-merge-schema-") as folder:
        root = Path(folder).resolve()
        for path, data in files.items():
            if path.startswith((".a2kay/ontology/", ".a2kay/aspects/")) and path.endswith(".yml"):
                destination = root / path
                if not destination.resolve().is_relative_to(root):
                    msg = f"unsafe schema path: {path}"
                    raise ValueError(msg)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
        store = OntologyStore(root / ".a2kay/ontology", aspects_dir=root / ".a2kay/aspects")
        store.load()
        if store.load_findings():
            msg = f"invalid merge ontology: {store.load_findings()}"
            raise ValueError(msg)
        return store


def record(data: bytes | None) -> Record | None:
    text = decoded(data)
    if not isinstance(text, str):
        return None
    document = documents.parse(text)
    return Record(dict(document.frontmatter), document.body)


def identity(path: str, data: bytes | None, schemas: Mapping[str, EntityType]) -> FileIdentity | None:
    if data is None or not is_indexable(path):
        return None
    held = record(data)
    return identify(path, held.fields if held is not None else {}, schemas)


def dump(held: Record | None, template: bytes | None) -> bytes | None:
    if held is None:
        return None
    document = documents.parse((template or b"").decode("utf-8"))
    return documents.dump(document.with_frontmatter(held.fields, body=held.body)).encode("utf-8")


def attachment_problems(
    files: Mapping[str, bytes], schemas: Mapping[str, EntityType], *, record_paths: Collection[str] | None = None
) -> list[str]:
    broken: list[str] = []
    for path in files if record_paths is None else record_paths:
        data = files[path]
        held = record(data) if identity(path, data, schemas) is not None else None
        entries = held.fields.get("attachments") if held is not None else None
        if not isinstance(entries, list):
            continue
        items: list[object] = entries
        for item in items:
            entry = AttachmentEntry.model_validate(item)
            name = safe_attachment_name(entry.name)
            target = (attachments_dir(Path(path)) / name).as_posix()
            content = files.get(target)
            if content is None:
                broken.append(target)
                continue
            digest, size = sha256(content).hexdigest(), len(content)
            if content.startswith(b"version https://git-lfs.github.com/spec/"):
                lines = content.splitlines()
                digest = next((line.removeprefix(b"oid sha256:").decode("ascii") for line in lines if line.startswith(b"oid sha256:")), "")
                sizes = [line.removeprefix(b"size ") for line in lines if line.startswith(b"size ")]
                size = int(sizes[0]) if len(sizes) == 1 and sizes[0].isdigit() else -1
            if entry.sha256 != digest or entry.size != size:
                broken.append(target)
    return broken


def problems(held: Record, kind: str, validator: ValidationService) -> list[str]:
    result = validator.validate_entity(Entity(type=kind, fields=dict(held.fields), body=held.body))
    return [f"{finding.check}:{finding.reason}" for finding in (*result.errors, *result.warnings)]


def deleted_links(before: Sequence[Mapping[str, bytes]], after: Mapping[str, bytes], schemas: Mapping[str, EntityType]) -> list[str]:
    current = {held.uri.anchor for path, data in after.items() if (held := identity(path, data, schemas)) is not None}
    keys: set[str] = set()
    for files in before:
        for path, data in files.items():
            held = identity(path, data, schemas)
            content = record(data) if held is not None else None
            if held is None or content is None or held.uri.anchor in current:
                continue
            aliases = content.fields.get("aliases")
            alias_values: list[object] = aliases if isinstance(aliases, list) else []
            names = [str(value) for value in alias_values]
            title = content.fields.get("title")
            legal_name = content.fields.get("legal_name")
            keys.update(
                node_keys(
                    held.type,
                    held.id,
                    title if isinstance(title, str) else None,
                    names,
                    legal_name if isinstance(legal_name, str) else None,
                )
            )
    broken: list[str] = []
    for path, data in after.items():
        held = identity(path, data, schemas)
        content = record(data) if held is not None else None
        if held is None or content is None:
            continue
        broken.extend(f"{path}: {anchor}" for anchor in references(path, data, schemas) if resolution_key(anchor) in keys)
    return broken


def references(path: str, data: bytes, schemas: Mapping[str, EntityType], *, content: Record | None = None) -> set[str]:
    content = record(data) if content is None else content
    if content is None:
        return set()
    held = identify(path, content.fields, schemas) if is_indexable(path) else None
    fields = schemas[held.type].fields if held is not None else ()
    parsed = parse_link_fields(fields, content.fields, schemas.keys())
    anchors = {link.anchor for _, _, link in iter_links(fields, parsed) if isinstance(link, Link)}
    anchors.update(link.anchor.partition("#")[0] for link in Markdown(content.body).wikilinks)
    anchors.update(link.anchor.partition("#")[0] for link in Markdown(json.dumps(content.fields, default=str)).wikilinks)
    return anchors
