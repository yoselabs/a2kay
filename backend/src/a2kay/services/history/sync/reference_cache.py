from __future__ import annotations

import logging
from hashlib import sha256
from typing import TYPE_CHECKING, Literal

import git_porcelain as git
from atomic_io import atomic_write_text
from pydantic import BaseModel, ConfigDict

from a2kay.core.uri import resolution_key
from a2kay.services.history.sync import snapshots
from a2kay.vaultfiles.documents import DocumentError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.git_blobs import Blobs


log = logging.getLogger(__name__)


class References(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    oid: str
    keys: set[str] | None


class CacheFile(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    version: Literal[1] = 1
    schema_digest: str
    paths: dict[str, References]


class ReferenceCache:
    def __init__(self, vault: Path, schemas: Mapping[str, EntityType]) -> None:
        directory = git.git_dir(vault)
        self.path = directory / "record-merge-references.json" if directory is not None else None
        digest = sha256("\n".join(schema.model_dump_json() for _, schema in sorted(schemas.items())).encode()).hexdigest()
        self.file = CacheFile(schema_digest=digest, paths={})
        self.schemas = schemas
        self.added = False
        if self.path is not None:
            try:
                cached = CacheFile.model_validate_json(self.path.read_bytes())
                if cached.schema_digest == digest:
                    self.file = cached
            except (OSError, ValueError):
                pass

    def references(self, path: str, oid: str, blobs: Blobs) -> set[str] | None:
        cached = self.file.paths.get(path)
        if cached is not None and cached.oid == oid:
            return cached.keys
        data = blobs.read(oid)
        try:
            keys = {resolution_key(anchor) for anchor in snapshots.references(path, data, self.schemas)} if data is not None else set()
        except DocumentError:
            keys = None
        self.file.paths[path] = References(oid=oid, keys=keys)
        self.added = True
        return keys

    def save(self, tree: Mapping[str, tuple[str, str]] | None) -> None:
        if not self.added or self.path is None:
            return
        if tree is not None:
            self.file.paths = {path: entry for path, entry in self.file.paths.items() if tree.get(path, ("", ""))[1] == entry.oid}
        try:
            atomic_write_text(self.path, self.file.model_dump_json())
        except (OSError, ValueError) as exc:
            log.warning("Cannot write merge reference cache (%s); references will be parsed again", type(exc).__name__)
