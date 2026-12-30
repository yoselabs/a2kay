from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from re import escape
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.uri import node_keys, resolution_key
from a2kay.core.vault.attachments import attachments_dir
from a2kay.core.vault.vault_paths import is_indexable
from a2kay.services.files.placement import RETIRED_IDS, retired_numbers
from a2kay.services.history.sync import snapshots
from a2kay.services.history.sync.identity_cache import IdentityCache
from a2kay.services.history.sync.records import OwnerRequiredError
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.services.git_blobs import Blobs
    from a2kay.vaultfiles.identity import FileIdentity


@dataclass
class Selection:
    reader: git.RealRepo
    blobs: Blobs
    trees: list[Mapping[str, tuple[str, str]]]
    schemas: Mapping[str, EntityType]
    indexes: list[dict[str, str]]
    selected: set[str]
    identity_cache: IdentityCache

    @classmethod
    def load(cls, vault: Path, revisions: Sequence[str], blobs: Blobs, ambient: Mapping[str, str]) -> Selection:
        reader = git.RealRepo(vault, ambient=ambient)
        trees = [reader.tree(revision) for revision in revisions]
        if any(tree is None for tree in trees):
            msg = "cannot read merge trees"
            raise ValueError(msg)
        entries: list[Mapping[str, tuple[str, str]]] = [tree.files for tree in trees if tree is not None]
        _protect_settings(entries[:3], blobs)
        schema_files = {
            path: data
            for path, (mode, oid) in entries[3].items()
            if mode in {"100644", "100755"}
            and path.startswith((".a2kay/ontology/", ".a2kay/aspects/"))
            and path.endswith(".yml")
            and (data := blobs.read(oid)) is not None
        }
        schemas = snapshots.ontology(schema_files).schemas
        changed: set[str] = set()
        for tip in revisions[1:3]:
            result = reader.run(vault, "diff-tree", "-r", "--no-renames", "--name-only", "-z", revisions[0], tip)
            changed.update(result.raw.decode("utf-8", "surrogateescape").split("\0")[:-1])
        selection = cls(reader, blobs, entries[:3], schemas, [], changed, IdentityCache(vault))
        identities: dict[tuple[str, str], FileIdentity | None] = {}
        selection.indexes = [selection.index(tree, identities) for tree in selection.trees]
        selection.identity_cache.save({oid for tree in selection.trees for _, oid in tree.values()})
        selection.expand(revisions[0])
        return selection

    def index(self, tree: Mapping[str, tuple[str, str]], identities: dict[tuple[str, str], FileIdentity | None]) -> dict[str, str]:
        found: dict[str, str] = {}
        for path, (mode, oid) in tree.items():
            if mode not in {"100644", "100755"} or not is_indexable(path):
                continue
            if (path, oid) not in identities:
                identities[path, oid] = self.identity(path, oid)
            held = identities[path, oid]
            if held is None:
                continue
            key = held.uri.anchor
            if key in found:
                self.selected.update((found[key], path))
            else:
                found[key] = path
        return found

    def identity(self, path: str, oid: str) -> FileIdentity | None:
        matches = [schema.placement.match(path) for schema in self.schemas.values()]
        matches = [match for match in matches if match is not None]
        if len(matches) == 1 and "id" in matches[0]:
            return identify(path, {}, self.schemas)
        return self.identity_cache.identity(path, oid, self.blobs, self.schemas)

    def expand(self, base: str) -> None:
        keys = self.reference_keys()
        if keys:
            self.select_holders(base, keys)
        roots: set[str] = set()
        directories = {parent.as_posix() for path in self.selected for parent in PurePosixPath(path).parents}
        for index in self.indexes:
            for key, path in index.items():
                kind = key.split("/", 1)[0]
                root = attachments_dir(Path(path)).as_posix()
                if path in self.selected or root in directories:
                    self.selected.add(path)
                    roots.add(root)
                    if self.schemas[kind].placement.is_container:
                        roots.add(Path(path).parent.as_posix())
        keys = {key for index in self.indexes for key, path in index.items() if path in self.selected}
        self.selected.update(path for index in self.indexes for key, path in index.items() if key in keys)
        self.selected.update(
            path for tree in self.trees for path in tree if any(parent.as_posix() in roots for parent in PurePosixPath(path).parents)
        )

    def reference_keys(self) -> set[str]:
        before, sent, late = self.indexes
        concerned = (before.keys() - sent.keys()) | (before.keys() - late.keys()) | (late.keys() - before.keys())
        keys: set[str] = set()
        for index, tree in zip(self.indexes, self.trees, strict=True):
            for key in concerned & index.keys():
                data = self.blobs.read(tree[index[key]][1])
                value = snapshots.record(data)
                fields = value.fields if value is not None else {}
                aliases = fields.get("aliases")
                alias_values: list[object] = aliases if isinstance(aliases, list) else []
                names = [str(alias) for alias in alias_values]
                title, legal_name = fields.get("title"), fields.get("legal_name")
                kind, id_ = key.split("/", 1)
                keys.update(
                    node_keys(
                        kind, id_, title if isinstance(title, str) else None, names, legal_name if isinstance(legal_name, str) else None
                    )
                )
        return keys

    def select_holders(self, base: str, keys: set[str]) -> None:
        patterns = _reference_patterns(keys, self.schemas)
        result = self.reader.try_run(self.reader.path, "grep", "-I", "-l", "-z", "-E", *patterns, base, "--", "*.md")
        if result.rc not in {0, 1}:
            msg = f"cannot inspect merge references: {result.err}"
            raise ValueError(msg)
        candidates = {item.partition(":")[2] for item in result.raw.decode("utf-8", "surrogateescape").split("\0") if item}
        tree = self.trees[0]
        for path in candidates & tree.keys() - self.selected:
            mode, oid = tree[path]
            data = self.blobs.read(oid) if mode in {"100644", "100755"} else None
            if data is not None and keys & {resolution_key(anchor) for anchor in snapshots.references(path, data, self.schemas)}:
                self.selected.add(path)

    def snapshots(self) -> list[dict[str, bytes]]:
        special = {path for tree in self.trees for path, (mode, _) in tree.items() if mode not in {"100644", "100755"}}
        return [
            {path: data for path in self.selected - special if path in tree and (data := self.blobs.read(tree[path][1])) is not None}
            for tree in self.trees
        ]

    @property
    def occupied(self) -> set[str]:
        versions = (tree.get(RETIRED_IDS) for tree in self.trees[1:])
        try:
            retired = [retired_numbers(self.blobs.read(entry[1])) for entry in versions if entry is not None]
        except ValueError as exc:
            raise OwnerRequiredError(str(exc), (RETIRED_IDS,)) from exc
        return set().union(*self.indexes, *retired)

    @property
    def occupied_paths(self) -> set[str]:
        return set().union(*self.trees)

    def read_record(self, path: str, revision: str) -> str | None:
        tree = self.reader.tree(revision)
        entry = tree.files.get(path) if tree is not None else None
        data = self.blobs.read(entry[1]) if entry is not None and entry[0] in {"100644", "100755"} else None
        value = snapshots.decoded(data)
        return value if isinstance(value, str) else None


def _protect_settings(trees: Sequence[Mapping[str, tuple[str, str]]], blobs: Blobs) -> None:
    protected: list[str] = []
    for path in set().union(*trees):
        if path == RETIRED_IDS or not path.startswith((".a2kay/", "ontology/")):
            continue
        entries = [tree.get(path) for tree in trees]
        if len(set(entries)) == 1 or any(entry is not None and entry[0] not in {"100644", "100755"} for entry in entries):
            continue
        values = [blobs.read(entry[1]) if entry is not None else None for entry in entries]
        if values[1] != values[2] and values[0] not in {values[1], values[2]}:
            protected.append(path)
    if protected:
        msg = f"owner must reconcile settings on both sides: {', '.join(sorted(protected))}"
        raise OwnerRequiredError(msg, tuple(protected))


def _reference_patterns(keys: set[str], schemas: Mapping[str, EntityType]) -> list[str]:
    fields = [spec for schema in schemas.values() for spec in schema.fields]
    names = {"ref"}
    while fields:
        spec = fields.pop()
        if spec.link_target is not None:
            names.add(spec.name)
        fields.extend(spec.fields or ())
    link_fields = "|".join(escape(name) for name in sorted(names))
    field_start = rf"(^[[:space:]]*-?[[:space:]]*|[{{,][[:space:]]*)[\"']?({link_fields})[\"']?[[:space:]]*:.*"
    mapping_title = r"(^[[:space:]]+|^[[:space:]]*-[[:space:]]+|[{,][[:space:]]*)[\"']?title[\"']?[[:space:]]*:.*"
    targets: list[str] = []
    for key in sorted(keys):
        kind, separator, id_ = key.rpartition("/")
        targets.append(escape(kind + separator) + ("0*" + escape(id_) if id_.isdigit() else escape(id_)))
    target = f"({'|'.join(targets)})"
    bounded = rf"(^|[^[:alnum:]_.-]){target}($|[^[:alnum:]_./-])"
    patterns = (
        rf"\[\[[[:space:]]*{target}([[:space:]#|]|\]|$)",
        field_start + bounded,
        mapping_title + bounded,
        rf"(^[[:space:]]+|^[[:space:]]*-[[:space:]]+)[\"']?{target}([[:space:],\"'}}]|\]|$)",
        r"&[[:alnum:]_-]+" + bounded,
    )
    return [argument for pattern in patterns for argument in ("-e", pattern)]
