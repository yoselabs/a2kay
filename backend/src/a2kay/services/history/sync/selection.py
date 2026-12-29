from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.vault.attachments import attachments_dir
from a2kay.core.vault.vault_paths import is_indexable
from a2kay.services.history.sync import snapshots
from a2kay.services.history.sync.records import OwnerRequiredError
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.services.git_blobs import Blobs


@dataclass
class Selection:
    reader: git.RealRepo
    blobs: Blobs
    trees: list[Mapping[str, tuple[str, str]]]
    schemas: Mapping[str, EntityType]
    indexes: list[dict[str, str]]
    selected: set[str]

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
        selection = cls(reader, blobs, entries[:3], schemas, [], changed)
        selection.indexes = [selection.index(tree) for tree in selection.trees]
        selection.expand(revisions[:3])
        return selection

    def index(self, tree: Mapping[str, tuple[str, str]]) -> dict[str, str]:
        found: dict[str, str] = {}
        for path, (mode, oid) in tree.items():
            if mode not in {"100644", "100755"} or not is_indexable(path):
                continue
            matches = [schema.placement.match(path) for schema in self.schemas.values()]
            matches = [match for match in matches if match is not None]
            if len(matches) == 1 and "id" in matches[0]:
                held = identify(path, {}, self.schemas)
            else:
                held = snapshots.identity(path, self.blobs.read(oid), self.schemas)
            if held is None:
                continue
            key = held.uri.anchor
            if key in found:
                msg = f"duplicate identity {key}: {found[key]}, {path}"
                raise OwnerRequiredError(msg)
            found[key] = path
        return found

    def expand(self, revisions: Sequence[str]) -> None:
        removed = any(key not in index for key in self.indexes[0] for index in self.indexes[1:])
        introduced = self.indexes[2].keys() - self.indexes[0].keys()
        patterns = ["-e", "attachments:"]
        if removed or introduced:
            patterns.extend(("-e", "\\[\\["))
            if any(field.link_target is not None or field.fields for schema in self.schemas.values() for field in schema.fields):
                patterns.extend(("-e", ":"))
        result = self.reader.try_run(self.reader.path, "grep", "-I", "-l", "-z", *patterns, *revisions, "--", "*.md")
        if result.rc not in {0, 1}:
            msg = f"cannot inspect merge references: {result.err}"
            raise ValueError(msg)
        self.selected.update(item.partition(":")[2] for item in result.raw.decode("utf-8", "surrogateescape").split("\0") if item)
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

    def snapshots(self) -> list[dict[str, bytes]]:
        special = {path for tree in self.trees for path, (mode, _) in tree.items() if mode not in {"100644", "100755"}}
        return [
            {path: data for path in self.selected - special if path in tree and (data := self.blobs.read(tree[path][1])) is not None}
            for tree in self.trees
        ]

    @property
    def occupied(self) -> set[str]:
        return set().union(*self.indexes)

    @property
    def occupied_paths(self) -> set[str]:
        return set().union(*self.trees)

    def read_record(self, path: str, revision: str) -> str | None:
        tree = self.reader.tree(revision)
        entry = tree.files.get(path) if tree is not None else None
        data = self.blobs.read(entry[1]) if entry is not None and entry[0] in {"100644", "100755"} else None
        return data.decode("utf-8") if data is not None else None


def _protect_settings(trees: Sequence[Mapping[str, tuple[str, str]]], blobs: Blobs) -> None:
    protected: list[str] = []
    for path in set().union(*trees):
        if not path.startswith((".a2kay/", "ontology/")):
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
