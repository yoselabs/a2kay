from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

import git_porcelain as git
from atomic_io import atomic_write_text
from pydantic import BaseModel, ConfigDict

from a2kay.services.history.sync import snapshots
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.git_blobs import Blobs
    from a2kay.vaultfiles.identity import FileIdentity


log = logging.getLogger(__name__)


class IdentityFields(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    type: str | int | None = None
    id: str | int | None = None


class CacheFile(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    version: Literal[1]
    blobs: dict[str, IdentityFields]


class IdentityCache:
    def __init__(self, vault: Path) -> None:
        directory = git.git_dir(vault)
        self.path = directory / "record-merge-identities.json" if directory is not None else None
        self.file = CacheFile(version=1, blobs={})
        self.added = False
        if self.path is not None:
            try:
                self.file = CacheFile.model_validate_json(self.path.read_bytes())
            except (OSError, ValueError):
                pass

    def identity(self, path: str, oid: str, blobs: Blobs, schemas: Mapping[str, EntityType]) -> FileIdentity | None:
        cached = self.file.blobs.get(oid)
        if cached is not None:
            return identify(path, cached.model_dump(exclude_unset=True), schemas)
        data = blobs.read(oid)
        if data is None:
            return None
        record = snapshots.record(data)
        fields = {key: value for key, value in record.fields.items() if key in {"type", "id"}} if record is not None else {}
        identity = identify(path, fields, schemas)
        if all(type(value) in {str, int, type(None)} for value in fields.values()):
            self.file.blobs[oid] = IdentityFields.model_validate(fields)
            self.added = True
        return identity

    def save(self, seen: Collection[str] | None) -> None:
        if not self.added or self.path is None:
            return
        if seen is not None:
            self.file.blobs = {oid: fields for oid, fields in self.file.blobs.items() if oid in seen}
        try:
            atomic_write_text(self.path, self.file.model_dump_json(exclude_unset=True))
        except (OSError, ValueError) as exc:
            log.warning("Cannot write merge identity cache (%s); the owner should inspect local history", type(exc).__name__)
