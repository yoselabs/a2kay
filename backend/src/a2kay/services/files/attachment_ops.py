"""What an entity's attachments take: ingest, projections and reads, over the store's collaborators."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.entity import AttachmentEntry, AttachmentProjection
from a2kay.core.files import frontmatter_io
from a2kay.core.typed_errors import (
    InvalidArgumentError,
    LfsMissingError,
    NotFoundError,
)
from a2kay.core.vault.attachments import WIRE_BYTES_LIMIT, is_text_name, projection_name, resolve_within
from a2kay.core.writes.write_scope import WriteScope
from a2kay.services.entity.store import (
    AttachmentBytes,
    AttachmentRef,
)
from a2kay.vaultfiles import attachments as rules

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.files.document import Document
    from a2kay.core.uri import EntityURI
    from a2kay.services.files.placement import EntityPlacement
    from a2kay.services.indexes import IndexSet
    from a2kay.vaultfiles.attachments import AttachmentStore


class AttachmentOps:
    """An entity's attachments, written and read through the store's placement, scope and indexes."""

    def __init__(
        self,
        *,
        placement: EntityPlacement,
        attachments: AttachmentStore,
        scope: WriteScope,
        indexes: IndexSet,
        read: Callable[[EntityURI], tuple[Path, Document]],
    ) -> None:
        self._placement = placement
        self._attachments = attachments
        self._scope = scope
        self._indexes = indexes
        self._read = read

    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> AttachmentEntry:
        path = self._placement.existing_path(ref.type, ref.id)
        if data is None:
            if file_path is None:
                msg = "attach requires file_path or data"
                raise InvalidArgumentError(msg, details={"argument": "file_path"})
            data, default_name = self._attachments.read_ingest_file(file_path)
            name = name or default_name
        if name is None:
            msg = "attach requires a name when bytes are supplied directly"
            raise InvalidArgumentError(msg, details={"argument": "name"})
        doc = frontmatter_io.read(path)
        existing = doc.frontmatter.get("attachments")
        entry = rules.prepare(existing, ref=f"{ref.type}/{ref.id}", data=data, name=name, media_type=media_type, role=role)
        if not is_text_name(entry.name) and not self._scope.binaries_allowed():
            msg = f"lfs_missing: {entry.name!r} is binary and git-lfs is not installed where the server commits; install git-lfs and retry"
            raise LfsMissingError(msg, details={"ref": f"{ref.type}/{ref.id}", "name": entry.name})
        if self._attachments.store(path, entry, data):
            WriteScope.touched(self._placement.rel(self._attachments.dir_for(path) / entry.name), entity=str(ref))
        if rules.recorded(existing, entry.name) == entry.stored():
            return entry  # the same bytes under the same entry: nothing to record
        frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "attachments": rules.record(existing, entry)}))
        WriteScope.touched(self._placement.rel(path), entity=str(ref))
        self._indexes.apply(changed=[self._placement.rel(path)])
        return entry

    def record_projection(
        self, ref: EntityURI, name: str, *, sha256: str | None, projection: AttachmentProjection, text: str | None
    ) -> bool:
        """Write attachment ``name``'s projection file and record ``projection`` on its entry (ADR 0054).

        Server-written and event-free: the job that converted the file calls it, and nothing
        else may write a projection. ``sha256`` is the hash of the bytes the job converted; an
        entry that now holds other bytes, or is gone, is left for the next run and False is
        returned. ``text`` is the projection's Markdown, ``None`` when there is none to write.
        """
        path = self._placement.existing_path(ref.type, ref.id)
        doc = frontmatter_io.read(path)
        existing = doc.frontmatter.get("attachments")
        held = rules.recorded(existing, name)
        if held is None or held.get("sha256") != sha256:
            return False
        if text is not None:
            folder = self._attachments.dir_for(path)
            target = resolve_within(folder, projection_name(name))
            target.write_text(text, encoding="utf-8")
            WriteScope.touched(self._placement.rel(target), entity=str(ref))
        entry = AttachmentEntry.model_validate({**held, "projection": projection.model_dump(exclude_none=True)})
        if held != entry.stored():
            frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "attachments": rules.record(existing, entry)}))
            WriteScope.touched(self._placement.rel(path), entity=str(ref))
        self._indexes.apply(changed=[self._placement.rel(path)])
        return True

    def read_projection(self, ref: EntityURI, name: str) -> str:
        """The text of attachment ``name``'s projection file; ``not_found`` when it is not on disk."""
        path = self._placement.existing_path(ref.type, ref.id)
        target = resolve_within(self._attachments.dir_for(path), projection_name(name))
        if not target.is_file():
            msg = f"projection missing: {self._placement.rel(target)}"
            raise NotFoundError(msg, details={"ref": f"{ref.type}/{ref.id}", "name": name})
        return target.read_text(encoding="utf-8")

    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef:
        path, doc = self._read(ref)
        chosen, bin_path, media_type, uri, stored = self._attachments.locate(ref.type, ref.id, doc, path, name)
        return AttachmentRef(
            name=chosen,
            media_type=media_type,
            uri=uri,
            filename=bin_path.name,
            size=stored if stored is not None else bin_path.stat().st_size,
        )

    def read_attachment(self, ref: EntityURI, name: str | None, *, limit: int = WIRE_BYTES_LIMIT) -> AttachmentBytes:
        path, doc = self._read(ref)
        chosen, bin_path, media_type, uri, _stored = self._attachments.locate(ref.type, ref.id, doc, path, name)
        payload = self._attachments.bytes_or_refuse(bin_path, ref=f"{ref.type}/{ref.id}", name=chosen, limit=limit)
        return AttachmentBytes(name=chosen, media_type=media_type, uri=uri, filename=bin_path.name, data=payload, size=len(payload))
