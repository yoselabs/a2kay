from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from a2kay.core.files import frontmatter_io
from a2kay.core.ids import id_problem
from a2kay.core.link import Link, iter_links, map_fields, parse_link_fields, render_link_fields
from a2kay.core.uri import EntityURI, canonical_id
from a2kay.core.vault.attachments import attachments_dir
from a2kay.core.vault.vault_paths import is_indexable
from a2kay.services.files.reid.place import substitute
from a2kay.services.files.reid.rewrite import Rewriter, attachment_links
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.vaultfiles.identity import FileIdentity


type FileContent = str | bytes | None
type Snapshot = Mapping[str, FileContent]


@dataclass(frozen=True)
class Renumbered:
    files: dict[str, FileContent]
    renames: list[tuple[str, str]]


@dataclass(frozen=True)
class Reservations:
    identities: frozenset[str] = frozenset()
    paths: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Record:
    path: str
    identity: FileIdentity


@dataclass(frozen=True)
class _Renumbering:
    schemas: Mapping[str, EntityType]
    moves: list[tuple[str, str]]
    paths: Mapping[str, str]
    references: Mapping[str, str]


class _Problem(Enum):
    OVERWRITE = "renumbering would overwrite {}"
    DUPLICATE = "duplicate identity {}: {}, {}"
    PATH_IDENTITY = "cannot renumber an identity not carried in its path: {}"
    CONTAINER = "container renumbering must move its directory: {}"
    DUPLICATED_LINK = "ambiguous provenance for duplicated base link {}"
    EDITED_LINK = "ambiguous provenance for edited base link {}"
    UNTYPED_LINK = "untyped link {!r} could name either colliding record"


class RenumberError(ValueError):
    def __init__(self, problem: _Problem, *details: str) -> None:
        super().__init__(problem.value.format(*details))


def renumber_collisions(
    base: Snapshot,
    published: Snapshot,
    late: Snapshot,
    schemas: Mapping[str, EntityType],
    *,
    reserved: Reservations = Reservations(),
) -> Renumbered:
    plan = _plan(base, published, late, schemas, reserved)
    if not plan.references:
        return Renumbered(dict(late), [])
    return Renumbered(_rewrite_files(base, late, _records(late, schemas), plan), list(plan.references.items()))


def _plan(
    base: Snapshot,
    published: Snapshot,
    late: Snapshot,
    schemas: Mapping[str, EntityType],
    reserved: Reservations,
) -> _Renumbering:
    before, sent, unsent = (_records(state, schemas) for state in (base, published, late))
    occupied = set(before) | set(sent) | set(unsent) | reserved.identities
    paths = {path for state in (base, published, late) for path, content in state.items() if content is not None} | reserved.paths
    moves: list[tuple[str, str]] = []
    renamed_paths: dict[str, str] = {}
    renames: list[tuple[str, str]] = []
    for key in sorted((sent.keys() & unsent.keys()) - before.keys(), key=lambda key: (unsent[key].path.count("/"), key)):
        record = unsent[key]
        if published[sent[key].path] == late[record.path]:
            continue
        schema = schemas[record.identity.type]
        if not _numbered(schema, record.identity.id):
            continue
        candidate = record.identity.id
        while True:
            candidate = _next_id(schema, candidate)
            new_ref = EntityURI(type=record.identity.type, id=candidate)
            new_path = _place(record, candidate, schema, moves)
            owned = _owned_moves(record.path, new_path, schema)
            destinations = [new for _, new in owned]
            if new_ref.anchor not in occupied and not any(
                path == dest or path.startswith(dest + "/") or dest.startswith(path + "/") for path in paths for dest in destinations
            ):
                break
        occupied.add(new_ref.anchor)
        paths.update(substitute(owned, path) for path, content in late.items() if content is not None)
        paths.add(new_path)
        renamed_paths[record.path] = new_path
        moves.extend(owned)
        renames.append((key, new_ref.anchor))
    return _Renumbering(schemas, moves, renamed_paths, dict(renames))


def _rewrite_files(
    base: Snapshot,
    late: Snapshot,
    unsent: Mapping[str, _Record],
    plan: _Renumbering,
) -> dict[str, FileContent]:
    by_path = {record.path: record for record in unsent.values()}
    out: dict[str, FileContent] = {}
    for path, content in late.items():
        destination = plan.paths.get(path, substitute(plan.moves, path))
        if destination in out:
            raise RenumberError(_Problem.OVERWRITE, destination)
        rewritten = content
        if isinstance(content, str) and content != base.get(path):
            old_content = base.get(path)
            original = old_content if isinstance(old_content, str) else ""
            rewritten = _rewrite_changes(original, content, plan.references)
            record = by_path.get(path)
            if record is not None:
                rewritten = _rewrite_fields(original, content, rewritten, plan.schemas[record.identity.type], plan)
        if isinstance(rewritten, str):
            prior = base.get(path)
            rewritten = attachment_links(rewritten, path, destination, plan.moves, base=prior if isinstance(prior, str) else "")
        if path in plan.paths and isinstance(rewritten, str):
            record = by_path[path]
            doc = frontmatter_io.parse(rewritten)
            if "id" in doc.frontmatter:
                new_id = plan.references[record.identity.uri.anchor].split("/", 1)[1]
                previous = doc.frontmatter["id"]
                doc.frontmatter["id"] = int(new_id) if isinstance(previous, int) and new_id.isdigit() else new_id
                rewritten = frontmatter_io.dump(doc)
        out[destination] = rewritten
    return out


def _records(state: Snapshot, schemas: Mapping[str, EntityType]) -> dict[str, _Record]:
    found: dict[str, _Record] = {}
    for path, text in state.items():
        if not isinstance(text, str) or not is_indexable(path):
            continue
        identity = identify(path, frontmatter_io.parse(text).frontmatter, schemas)
        if identity is None:
            continue
        key = identity.uri.anchor
        if key in found:
            raise RenumberError(_Problem.DUPLICATE, key, found[key].path, path)
        found[key] = _Record(path, identity)
    return found


def _numbered(schema: EntityType, id_: str) -> bool:
    return schema.id.type in {"number", "date", "instant"} and id_problem(schema, id_) is None


def _next_id(schema: EntityType, id_: str) -> str:
    if schema.id.type == "number":
        return str(int(id_) + 1)
    root, _, suffix = id_.rpartition("-")
    if id_problem(schema, root) is None:
        return f"{root}-{int(suffix) + 1}"
    return f"{id_}-2"


def _place(record: _Record, id_: str, schema: EntityType, moves: list[tuple[str, str]]) -> str:
    args: dict[str, object] = dict(record.identity.captures)
    args["id"] = id_
    if "id" not in record.identity.captures:
        if "slug" not in record.identity.captures:
            raise RenumberError(_Problem.PATH_IDENTITY, record.path)
        args["slug"] = id_
    if "parent_path" in record.identity.captures:
        args["parent_path"] = substitute(moves, record.identity.captures["parent_path"])
    return schema.placement.path_for(args)


def _owned_moves(old: str, new: str, schema: EntityType) -> list[tuple[str, str]]:
    if schema.placement.is_container:
        old_dir, new_dir = str(PurePosixPath(old).parent), str(PurePosixPath(new).parent)
        if old_dir in {".", new_dir}:
            raise RenumberError(_Problem.CONTAINER, old)
        return [(old_dir, new_dir)]
    return [(old, new), (attachments_dir(Path(old)).as_posix(), attachments_dir(Path(new)).as_posix())]


def _preserved(
    base: Sequence[str], late: Sequence[str], base_spelling: Sequence[str], late_spelling: Sequence[str], affected: Collection[str]
) -> set[int]:
    remaining = Counter(base)
    exact = Counter(zip(base, base_spelling, strict=True))
    late_exact = Counter(zip(late, late_spelling, strict=True))
    for pair, count in exact.items():
        if pair[0] in affected and late_exact[pair] > count:
            raise RenumberError(_Problem.DUPLICATED_LINK, pair[0])
    preserved: set[int] = set()
    for i, pair in enumerate(zip(late, late_spelling, strict=True)):
        if exact[pair]:
            preserved.add(i)
            exact[pair] -= 1
            remaining[pair[0]] -= 1
    unmatched = Counter(key for i, key in enumerate(late) if i not in preserved)
    for key, count in remaining.items():
        if key in affected and count and unmatched[key] > count:
            raise RenumberError(_Problem.EDITED_LINK, key)
    for i, key in enumerate(late):
        if i not in preserved and remaining[key]:
            preserved.add(i)
            remaining[key] -= 1
    return preserved


def _rewrite_changes(base: str, late: str, renames: Mapping[str, str]) -> str:
    rewriter = Rewriter(renames)
    before = rewriter.occurrences(base)
    after = rewriter.occurrences(late)
    preserved = _preserved(
        [key for key, _, _, _ in before],
        [key for key, _, _, _ in after],
        [base[start:stop] for _, start, stop, _ in before],
        [late[start:stop] for _, start, stop, _ in after],
        renames.keys(),
    )
    ambiguous = {old.split("/", 1)[1] for old in renames}
    out: list[str] = []
    end = 0
    for i, (key, start, stop, replacement) in enumerate(after):
        out.append(late[end:start])
        if i in preserved:
            out.append(late[start:stop])
        else:
            if "/" not in key and canonical_id(key) in ambiguous:
                raise RenumberError(_Problem.UNTYPED_LINK, key)
            out.append(replacement)
        end = stop
    out.append(late[end:])
    return "".join(out)


def _rewrite_fields(base: str, original: str, rewritten: str, schema: EntityType, plan: _Renumbering) -> str:
    schemas, renames = plan.schemas, plan.references
    before = parse_link_fields(schema.fields, frontmatter_io.parse(base).frontmatter, schemas.keys())
    doc = frontmatter_io.parse(original)
    parsed = parse_link_fields(schema.fields, doc.frontmatter, schemas.keys())
    old_links = [value for _, _, value in iter_links(schema.fields, before) if isinstance(value, Link)]
    links = [value for _, _, value in iter_links(schema.fields, parsed) if isinstance(value, Link)]
    preserved = _preserved(
        [value.anchor for value in old_links],
        [value.anchor for value in links],
        [value.stored for value in old_links],
        [value.stored for value in links],
        renames.keys(),
    )
    ambiguous = {old.split("/", 1)[1] for old in renames}
    index = 0

    def each(raw: object, spec: FieldSpec, _where: str, _holder: Mapping[str, object]) -> object:
        nonlocal index
        values = parse_link_fields([spec], {spec.name: raw}, schemas.keys())[spec.name]
        items: list[object] = values if isinstance(values, list) else [values]
        changed = False
        replacements: list[object] = []
        for value in items:
            replacement = value
            if isinstance(value, Link):
                if index not in preserved and value.ref is None and canonical_id(value.text) in ambiguous:
                    raise RenumberError(_Problem.UNTYPED_LINK, value.text)
                if index not in preserved and value.ref is not None and value.ref.anchor in renames:
                    type_, id_ = renames[value.ref.anchor].split("/", 1)
                    replacement = Link(ref=EntityURI(type=type_, id=id_), text=value.text, bare=value.bare)
                    changed = True
                index += 1
            replacements.append(replacement)
        if not changed:
            return raw
        return render_link_fields(replacements if isinstance(values, list) else replacements[0])

    fields = map_fields(schema.fields, doc.frontmatter, each)
    link_fields = {where.split(".", 1)[0] for where, _, _ in iter_links(schema.fields, parsed)}
    result = frontmatter_io.parse(rewritten)
    updated = {key: fields[key] for key in link_fields if fields[key] != result.frontmatter.get(key)}
    if not updated:
        return rewritten
    result.frontmatter.update(updated)
    return frontmatter_io.dump(result)


__all__ = ["Renumbered", "renumber_collisions"]
