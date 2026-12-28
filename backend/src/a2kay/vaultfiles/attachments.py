from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import TYPE_CHECKING, cast

import any_file

from a2kay.core.entity import AttachmentEntry, AttachmentProjection
from a2kay.core.secret_names import refuse_secret_name
from a2kay.core.typed_errors import (
    AmbiguousAttachmentError,
    AttachmentBinaryAsTextError,
    AttachmentNameCollisionError,
    AttachmentTooLargeError,
    InvalidArgumentError,
    NoAttachmentError,
    NotFoundError,
)
from a2kay.core.vault import attachments as att
from a2kay.core.vault.attachments import WIRE_BYTES_LIMIT
from a2kay.vaultfiles import projection

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.files.document import Document

_MAX_ATTACHMENT_BYTES: int = 1024 * 1024 * 1024

_ALLOWED_MEDIA_PREFIXES: tuple[str, ...] = ("audio/", "image/", "model/", "text/", "video/")
_ALLOWED_MEDIA_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "application/json",
        "application/x-ndjson",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
        "application/vnd.ms-powerpoint",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
    },
)


def _resolve_media_type(name: str, declared: str | None) -> str:
    return any_file.media_type(name, declared)


def _media_type_allowed(media_type: str) -> bool:
    return media_type in _ALLOWED_MEDIA_TYPES or media_type.startswith(_ALLOWED_MEDIA_PREFIXES)


def _allowed_media() -> list[str]:
    return [*(f"{prefix}*" for prefix in _ALLOWED_MEDIA_PREFIXES), *sorted(_ALLOWED_MEDIA_TYPES)]


def _entries(existing: object) -> list[dict[str, object]]:
    held: list[object] = existing if isinstance(existing, list) else []
    return [dict(cast("dict[str, object]", e)) for e in held if isinstance(e, dict)]


def prepare(existing: object, *, ref: str, data: bytes, name: str, media_type: str | None, role: str) -> AttachmentEntry:
    clean = att.safe_attachment_name(name)
    refuse_secret_name(clean, argument="name")
    twin = att.name_collision([str(e.get("name") or "") for e in _entries(existing)], clean)
    if twin is not None:
        msg = f"attachment_name_collision: {clean!r} differs from {twin!r} only by case or normalization"
        raise AttachmentNameCollisionError(msg, details={"ref": ref, "name": clean, "existing": twin})
    _refuse_projection_name(existing, clean, ref=ref)
    if len(data) > _MAX_ATTACHMENT_BYTES:
        raise _too_large(len(data))
    resolved = _resolve_media_type(clean, media_type)
    if not _media_type_allowed(resolved):
        msg = f"attachment_type_not_allowed: {resolved}"
        raise InvalidArgumentError(msg, details={"argument": "media_type", "value": resolved, "allowed": _allowed_media()})
    if att.is_text_name(clean) and att.looks_binary(data):
        msg = f"attachment_binary_as_text: {clean!r} has a text extension but holds binary bytes; attach it under a binary extension"
        raise AttachmentBinaryAsTextError(msg, details={"ref": ref, "name": clean})
    digest = hashlib.sha256(data).hexdigest()
    held = recorded(existing, clean)
    kept = held.get("projection") if held is not None and held.get("sha256") == digest else None
    mirror = AttachmentProjection.model_validate(kept) if isinstance(kept, dict) else projection.initial(clean, resolved)
    return AttachmentEntry(name=clean, media_type=resolved, size=len(data), sha256=digest, role=role, projection=mirror)


def _refuse_projection_name(existing: object, name: str, *, ref: str) -> None:
    names = [str(e.get("name") or "") for e in _entries(existing)]
    mirrored = next((n for n in names if att.projection_name(n) == name and projection.converts(n)), None)
    overwritten = att.projection_name(name) if projection.converts(name) and att.projection_name(name) in names else None
    clash = mirrored or overwritten
    if clash is not None:
        mirrored_by, mirror = min(name, clash, key=len), max(name, clash, key=len)
        msg = f"attachment_name_collision: {mirror!r} is where the projection of {mirrored_by!r} is written"
        raise AttachmentNameCollisionError(msg, hint="attach it under another name", details={"ref": ref, "name": name, "existing": clash})


def recorded(existing: object, name: str) -> dict[str, object] | None:
    return next((e for e in _entries(existing) if str(e.get("name") or "") == name), None)


def record(existing: object, entry: AttachmentEntry) -> list[dict[str, object]]:
    entries = _entries(existing)
    payload = entry.stored()
    for i, present in enumerate(entries):
        if str(present.get("name") or "") == entry.name:
            entries[i] = payload
            break
    else:
        entries.append(payload)
    return entries


def choose(names: Sequence[str], name: str | None, *, type_: str, id_: str) -> str:
    ref = f"{type_}/{id_}"
    if not names:
        msg = f"no_attachment: {ref}"
        raise NoAttachmentError(msg, details={"ref": ref})
    if name is not None:
        if name in names:
            return name
        msg = f"no_attachment: {ref} name={name!r}"
        raise NoAttachmentError(msg, hint=f"this entity's attachments are: {', '.join(names)}", details={"ref": ref})
    if len(names) > 1:
        msg = f"ambiguous_attachment: {ref} has {len(names)} attachments"
        raise AmbiguousAttachmentError(msg, hint="pass `name`", details={"ref": ref, "names": list(names)})
    return names[0]


def _too_large(size: int) -> AttachmentTooLargeError:
    msg = f"attachment_too_large: {size} > {_MAX_ATTACHMENT_BYTES}"
    return AttachmentTooLargeError(msg, details={"size": size, "limit": _MAX_ATTACHMENT_BYTES, "boundary": "ingest"})


ATTACH_DIRS_ENV = "A2KAY_ATTACH_DIRS"
_DEFAULT_ATTACH_DIRS = ("~/Workspaces", "~/Downloads")
ATTACH_SCRATCH_GLOBS_ENV = "A2KAY_ATTACH_SCRATCH_GLOBS"
_DEFAULT_SCRATCH_GLOBS = (f"/tmp/claude-{os.getuid()}/*/*/scratchpad", "~/.codex/worktrees/*/*")  # noqa: S108


def _expand(pattern: Path) -> list[Path]:
    return sorted(Path(pattern.anchor).glob(str(pattern.relative_to(pattern.anchor)))) if pattern.is_absolute() else []


def scratch_globs() -> list[str]:
    raw = os.environ.get(ATTACH_SCRATCH_GLOBS_ENV)
    return [g for g in (raw.split(os.pathsep) if raw else _DEFAULT_SCRATCH_GLOBS) if g.strip()]


def attach_roots(vault: Path) -> list[Path]:
    raw = os.environ.get(ATTACH_DIRS_ENV)
    dirs = raw.split(os.pathsep) if raw else list(_DEFAULT_ATTACH_DIRS)
    if inbox := os.environ.get("A2KAY_INBOX_DIR"):
        dirs.append(inbox)
    if calls := os.environ.get("A2KAY_CALLS_DIR"):
        dirs.append(calls)
    scratch = [d.resolve() for g in scratch_globs() for d in _expand(Path(g).expanduser()) if d.is_dir()]
    return [vault.resolve(), *(Path(d).expanduser().resolve() for d in dirs if d.strip()), *scratch]


def allowed_ingest_path(file_path: str, vault: Path, *, argument: str = "file_path") -> Path:
    given = Path(file_path).expanduser()
    resolved = given.resolve()
    roots = attach_roots(vault)
    if not any(resolved.is_relative_to(root) for root in roots):
        allowed = [str(r) for r in roots]
        where = f"{file_path} resolves to {resolved}, which is" if resolved != given.absolute() else f"{file_path} is"
        patterns = scratch_globs()
        msg = (
            f"attachment_path_not_allowed: {where} outside the folders a file may be attached from: {', '.join(allowed)}; "
            f"nor in an agent scratchpad or worktree matching: {', '.join(patterns)}"
        )
        raise InvalidArgumentError(
            msg, details={"argument": argument, "value": file_path, "allowed": allowed, "allowed_patterns": patterns}
        )
    return resolved


def read_local_file(file_path: str, vault: Path) -> tuple[bytes, str]:
    src = allowed_ingest_path(file_path, vault)
    if not src.is_file():
        msg = f"attachment_not_a_file: {file_path}"
        raise InvalidArgumentError(msg, details={"argument": "file_path", "value": file_path})
    size = src.stat().st_size
    if size > _MAX_ATTACHMENT_BYTES:
        raise _too_large(size)
    return src.read_bytes(), Path(file_path).name


class AttachmentStore:
    def __init__(self, vault: Path) -> None:
        self._vault = vault

    def read_ingest_file(self, file_path: str) -> tuple[bytes, str]:
        return read_local_file(file_path, self._vault)

    def dir_for(self, entity_path: Path) -> Path:
        return att.attachments_dir(entity_path)

    def store(self, entity_path: Path, entry: AttachmentEntry, data: bytes) -> bool:
        store_dir = self.dir_for(entity_path)
        target = att.resolve_within(store_dir, entry.name)
        if target.is_file() and target.stat().st_size == entry.size and hashlib.sha256(target.read_bytes()).hexdigest() == entry.sha256:
            return False
        store_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return True

    def select(self, type_: str, id_: str, doc: Document, path: Path, name: str | None) -> tuple[str, str, str | None]:
        store_dir = self.dir_for(path)
        candidates: list[tuple[str, str, str | None]] = []
        for entry in _entries(doc.frontmatter.get("attachments")):
            att_name = str(entry.get("name") or "")
            if not att_name:
                continue
            rel = str((store_dir / att_name).relative_to(self._vault))
            media_type = entry.get("media_type")
            candidates.append((att_name, rel, media_type if isinstance(media_type, str) else None))

        chosen = choose([c[0] for c in candidates], name, type_=type_, id_=id_)
        return next(c for c in candidates if c[0] == chosen)

    def locate(self, type_: str, id_: str, doc: Document, path: Path, name: str | None) -> tuple[str, Path, str | None, str, int | None]:
        chosen_name, ref, media_type = self.select(type_, id_, doc, path, name)
        bin_path = att.resolve_within(self._vault, ref)
        if not bin_path.is_file():
            msg = f"attachment binary missing: {ref}"
            raise NotFoundError(msg, details={"ref": f"{type_}/{id_}"})
        return chosen_name, bin_path, media_type, att.attachment_uri(type_, id_, chosen_name), self.stored_size(doc, chosen_name)

    @staticmethod
    def stored_size(doc: Document, name: str) -> int | None:
        for entry in _entries(doc.frontmatter.get("attachments")):
            if str(entry.get("name") or "") == name:
                size: object = entry.get("size")
                return size if isinstance(size, int) else None
        return None

    @staticmethod
    def bytes_or_refuse(bin_path: Path, *, ref: str, name: str, limit: int = WIRE_BYTES_LIMIT) -> bytes:
        size = bin_path.stat().st_size
        if size > limit:
            raise wire_too_large(size, limit, ref=ref, name=name)
        return bin_path.read_bytes()


def wire_too_large(size: int, limit: int, *, ref: str, name: str) -> AttachmentTooLargeError:
    msg = f"attachment_too_large: {size} > {limit} bytes, the wire ceiling"
    return AttachmentTooLargeError(
        msg,
        hint='call `attachment` again with format="link" for its name, type and size',
        details={"size": size, "limit": limit, "boundary": "wire", "ref": ref, "name": name},
    )


__all__ = ["_MAX_ATTACHMENT_BYTES", "AttachmentEntry", "AttachmentStore", "choose", "prepare", "record", "recorded", "wire_too_large"]
