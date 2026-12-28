"""Raw attachments — the rules every entity store applies, and the bytes on disk.

Internal to :class:`~a2kay.services.entity.store.EntityStore`; not part of its interface.
The rules (:func:`prepare`, :func:`record`, :func:`choose`) are plain functions both the
vault store and the in-memory store call, so the two refuse the same input for the same
reason and record the same entry. :class:`AttachmentStore` is the vault store's half: bytes
in the entity's folder, located and boundary-checked on the way out.
The generic ``0..N`` raw attachment model (entity-attachments, D-1/D-2/D-3): store bytes
under the entity's own directory, describe them as ``{name, media_type, size, role}``,
and pick + boundary-check one on download.

Attachments live inside the entity store rather than beside it because their location is
derived from the entity's own file shape (``README.md`` → ``{dir}/attachments/``, else
``{stem}.attachments/``). Splitting them out would export that rule back above the store,
which is the coupling the store exists to remove.

This module writes **bytes**, never documents. Recording an attachment in the entity's
``attachments`` frontmatter is a write like any other and belongs to the store, so
:meth:`AttachmentStore.store` returns the entry it wants recorded and the store merges
it. That is what removed this module's old back-reference to the router's ``_refresh``.

Bytes enter only by a path the server reads itself (``_read_ingest_file``, fed by
``create``/``update``'s ``file_path``) or by an internal caller handing ``_attach``
bytes directly (the drop-directory adopt-sweep). There is no public inline-bytes
ingress: an LLM caller cannot produce raw bytes, and the old ``file: bytes`` param
silently UTF-8-encoded a path string and stored it as the file's content
(attachment-ingestion §1, ADR 0034 clause 5).
"""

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

# On-disk store cap. The vault's real sidecars run to ~155 MB call recordings and
# genome VCFs, which the previous 100 MiB cap refused outright — so 1 GiB, permissive
# but finite (attachment-ingestion §7 / design D10). A payload exceeding this fails
# `attachment_too_large` before any byte is written.
#
# Distinct from `WIRE_BYTES_LIMIT` (1 MiB) and deliberately so: this governs what may
# land on disk, the wire ceiling what may cross the MCP wire. An attachment between
# the two still stores fine and simply refuses to stream, returning a resource_link.
_MAX_ATTACHMENT_BYTES: int = 1024 * 1024 * 1024

# Media-type allowlist. Permissive for the KB's real types (audio, images, 3D models such
# as a room scan, pdf, office docs, text, json) — everything else is refused
# `attachment_type_not_allowed`.
# Wildcard prefixes (`audio/`) match by family; exact strings match the type whole.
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
    """Media type for an attachment: caller-declared, else guessed from extension.

    Falls back to ``application/octet-stream`` when unknown so the allowlist check
    can refuse an unrecognized binary rather than silently accepting it. The table is
    ``any-file``'s own, never the host's ``/etc/mime.types`` (a2kay-6cqa: a slim image
    has none, and ``.xlsx``/``.docx`` were refused there)."""
    return any_file.media_type(name, declared)


def _media_type_allowed(media_type: str) -> bool:
    return media_type in _ALLOWED_MEDIA_TYPES or media_type.startswith(_ALLOWED_MEDIA_PREFIXES)


def _allowed_media() -> list[str]:
    """The media types an attachment may have, as an agent reads them (``image/*``)."""
    return [*(f"{prefix}*" for prefix in _ALLOWED_MEDIA_PREFIXES), *sorted(_ALLOWED_MEDIA_TYPES)]


def _entries(existing: object) -> list[dict[str, object]]:
    """The recorded entries of an ``attachments`` frontmatter value: anything but a list of mappings records none."""
    held: list[object] = existing if isinstance(existing, list) else []
    return [dict(cast("dict[str, object]", e)) for e in held if isinstance(e, dict)]


def prepare(existing: object, *, ref: str, data: bytes, name: str, media_type: str | None, role: str) -> AttachmentEntry:
    """Check an attachment of ``ref`` (``type/id``) against every rule and describe it;
    write nothing.

    The one place the rules live, so every entity store refuses the same input with the
    same code and records the same entry (AGENTS.md: two backends behind one surface
    return the same types). Raises ``invalid_argument`` (a bad name or media type),
    ``secret_file_name`` (a secret file's name), ``attachment_name_collision``, ``attachment_too_large`` or
    ``attachment_binary_as_text``.
    """
    clean = att.safe_attachment_name(name)
    # Before the media type: `.env` and `id_rsa` have no extension and would otherwise be
    # refused as an unknown type, which tells the agent nothing about the real reason.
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
    # A text name is committed as ordinary git content; binary bytes under it would be too.
    if att.is_text_name(clean) and att.looks_binary(data):
        msg = f"attachment_binary_as_text: {clean!r} has a text extension but holds binary bytes; attach it under a binary extension"
        raise AttachmentBinaryAsTextError(msg, details={"ref": ref, "name": clean})
    digest = hashlib.sha256(data).hexdigest()
    held = recorded(existing, clean)
    # The same bytes again keep the projection already made of them; new bytes start over.
    kept = held.get("projection") if held is not None and held.get("sha256") == digest else None
    mirror = AttachmentProjection.model_validate(kept) if isinstance(kept, dict) else projection.initial(clean, resolved)
    return AttachmentEntry(name=clean, media_type=resolved, size=len(data), sha256=digest, role=role, projection=mirror)


def _refuse_projection_name(existing: object, name: str, *, ref: str) -> None:
    """A projection file sits beside its attachment as ``{name}.md`` (ADR 0054): an attachment may
    neither take a projection's name nor be a file whose projection would overwrite another attachment."""
    names = [str(e.get("name") or "") for e in _entries(existing)]
    mirrored = next((n for n in names if att.projection_name(n) == name and projection.converts(n)), None)
    overwritten = att.projection_name(name) if projection.converts(name) and att.projection_name(name) in names else None
    clash = mirrored or overwritten
    if clash is not None:
        mirrored_by, mirror = min(name, clash, key=len), max(name, clash, key=len)
        msg = f"attachment_name_collision: {mirror!r} is where the projection of {mirrored_by!r} is written"
        raise AttachmentNameCollisionError(msg, hint="attach it under another name", details={"ref": ref, "name": name, "existing": clash})


def recorded(existing: object, name: str) -> dict[str, object] | None:
    """The recorded entry named ``name``, if any."""
    return next((e for e in _entries(existing) if str(e.get("name") or "") == name), None)


def record(existing: object, entry: AttachmentEntry) -> list[dict[str, object]]:
    """The entity's new ``attachments`` list, with ``entry`` upserted by name.

    Upsert, never append. Appending blindly poisons the entity: a second entry under
    one name makes :func:`choose` see two candidates, so every name-less ``download``
    afterwards fails ``ambiguous_attachment``. Idempotent re-ingest is also a
    precondition for the adopt-sweep, which re-sees each file on every tick.
    """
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
    """Pick one attachment by name, or the sole one; ``no_attachment`` / ``ambiguous_attachment``."""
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


#: The folders besides the vault ``attach.local_file`` may read from, ``os.pathsep``-separated
#: (attach-allowlist). Without a list the server read any file it could: one prompt-injected
#: call put ``~/.ssh/config`` into a synced git vault, whose history keeps it after a delete.
ATTACH_DIRS_ENV = "A2KAY_ATTACH_DIRS"
_DEFAULT_ATTACH_DIRS = ("~/Workspaces", "~/Downloads")
#: Glob patterns for the agents' own scratch folders, ``os.pathsep``-separated in the env var. Only
#: folders that exist now count; a same-host server only (an off-host server never reads a caller's
#: file). Claude Code: ``/tmp/claude-<uid>/<cwd, "/" as "-">/<session>/scratchpad``. The Mac and
#: Claude Desktop forms are not known yet: add them here or in ``A2KAY_ATTACH_SCRATCH_GLOBS``.
ATTACH_SCRATCH_GLOBS_ENV = "A2KAY_ATTACH_SCRATCH_GLOBS"
#: Codex keeps each task's checkout under ``~/.codex/worktrees/<id>/<repo>``: those folders and no other part of
#: ``~/.codex`` (its auth, sessions and logs are not files to attach). Never all of ``/tmp``: it is shared.
_DEFAULT_SCRATCH_GLOBS = (f"/tmp/claude-{os.getuid()}/*/*/scratchpad", "~/.codex/worktrees/*/*")  # noqa: S108


def _expand(pattern: Path) -> list[Path]:
    """The folders an absolute glob pattern matches now."""
    return sorted(Path(pattern.anchor).glob(str(pattern.relative_to(pattern.anchor)))) if pattern.is_absolute() else []


def scratch_globs() -> list[str]:
    """The patterns of the agents' scratch and working folders (Claude Code's scratchpads, Codex's worktrees)."""
    raw = os.environ.get(ATTACH_SCRATCH_GLOBS_ENV)
    return [g for g in (raw.split(os.pathsep) if raw else _DEFAULT_SCRATCH_GLOBS) if g.strip()]


def attach_roots(vault: Path) -> list[Path]:
    """The folders a local file may be attached from: the vault, the allowed folders, the inbox, the agent scratchpads."""
    raw = os.environ.get(ATTACH_DIRS_ENV)
    dirs = raw.split(os.pathsep) if raw else list(_DEFAULT_ATTACH_DIRS)
    if inbox := os.environ.get("A2KAY_INBOX_DIR"):
        dirs.append(inbox)
    if calls := os.environ.get("A2KAY_CALLS_DIR"):  # the recorder's folder, read by the import-calls job
        dirs.append(calls)
    scratch = [d.resolve() for g in scratch_globs() for d in _expand(Path(g).expanduser()) if d.is_dir()]
    return [vault.resolve(), *(Path(d).expanduser().resolve() for d in dirs if d.strip()), *scratch]


def allowed_ingest_path(file_path: str, vault: Path, *, argument: str = "file_path") -> Path:
    """``file_path`` resolved (``..`` and symlinks followed), when it sits in an allowed folder.

    Refused ``invalid_argument`` naming the allowed folders otherwise, before the file is opened;
    ``argument`` is what the caller sent the path as.
    """
    given = Path(file_path).expanduser()
    resolved = given.resolve()
    roots = attach_roots(vault)
    if not any(resolved.is_relative_to(root) for root in roots):
        allowed = [str(r) for r in roots]
        # A symlink or `..` sits in an allowed folder by its name: say where it leads.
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
    """Read a local file for ingest; return ``(bytes, default_attachment_name)``.

    Every guard fires BEFORE the file is opened, which is the whole point
    (attachment-ingestion §2 / design D3):

    * :func:`allowed_ingest_path` — a path outside the vault and the allowed folders,
      after ``..`` and symlinks are followed, is refused ``attachment_path_not_allowed``;
    * ``is_file()`` — a directory, a FIFO, or a device node is refused
      ``invalid_argument`` (``argument=file_path``). Reading a FIFO would block the server forever.
    * ``stat().st_size`` — over the store cap is refused ``attachment_too_large``
      without the bytes ever entering memory. ``_attach``'s ``len(file)`` check
      stays as a belt-and-braces guard for the internal callers that hand it
      bytes directly (the adopt-sweep), but it is far too late for a 20 GB path.

    The returned default name is the path's basename; the caller may override it
    with an explicit ``attachment_name``. Both are then sanitized by ``_attach``.
    """
    src = allowed_ingest_path(file_path, vault)
    if not src.is_file():
        msg = f"attachment_not_a_file: {file_path}"
        raise InvalidArgumentError(msg, details={"argument": "file_path", "value": file_path})
    size = src.stat().st_size
    if size > _MAX_ATTACHMENT_BYTES:
        raise _too_large(size)
    return src.read_bytes(), Path(file_path).name


class AttachmentStore:
    """Raw attachment bytes under one vault."""

    def __init__(self, vault: Path) -> None:
        self._vault = vault

    def read_ingest_file(self, file_path: str) -> tuple[bytes, str]:
        """:func:`read_local_file` against this vault."""
        return read_local_file(file_path, self._vault)

    def dir_for(self, entity_path: Path) -> Path:
        """Directory that holds an entity's raw attachments (D-1).

        Thin wrapper over the shared :func:`a2kay.core.vault.attachments.attachments_dir`
        so the store (write) and the projection job (read) resolve the same layout.
        """
        return att.attachments_dir(entity_path)

    def store(self, entity_path: Path, entry: AttachmentEntry, data: bytes) -> bool:
        """Write the bytes of an entry :func:`prepare` returned, under the entity's attachments folder.

        Returns False, writing nothing, when the file there already holds these bytes. The
        storage path is asserted inside the folder before the folder is even created.
        """
        store_dir = self.dir_for(entity_path)
        target = att.resolve_within(store_dir, entry.name)
        if target.is_file() and target.stat().st_size == entry.size and hashlib.sha256(target.read_bytes()).hexdigest() == entry.sha256:
            return False
        store_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return True

    def select(self, type_: str, id_: str, doc: Document, path: Path, name: str | None) -> tuple[str, str, str | None]:
        """Pick one attachment ref (vault-relative) + its name/media_type.

        Reads the ``attachments`` list. Enforces the name/sole/ambiguous rules (D-3).
        Returns ``(name, ref, media_type)``; the ref is not yet boundary-checked —
        the caller does that via ``resolve_within(vault_root, ref)``.
        """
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
        """Resolve + boundary-check one attachment; the shared path for both retrieval verbs.

        Returns ``(chosen_name, bin_path, media_type, uri, stored_size)``. The
        ``resolve_within`` vault-boundary check runs BEFORE any read (refusing an
        escaping ref with ``invalid_argument``); a missing binary raises
        ``NotFoundError``. Shared by ``download`` and ``fetch_resource`` so the boundary
        check and ceiling live on one code path (surface-hardening F1)."""
        chosen_name, ref, media_type = self.select(type_, id_, doc, path, name)
        bin_path = att.resolve_within(self._vault, ref)
        if not bin_path.is_file():
            msg = f"attachment binary missing: {ref}"
            raise NotFoundError(msg, details={"ref": f"{type_}/{id_}"})
        return chosen_name, bin_path, media_type, att.attachment_uri(type_, id_, chosen_name), self.stored_size(doc, chosen_name)

    @staticmethod
    def stored_size(doc: Document, name: str) -> int | None:
        """The recorded byte size of attachment ``name`` from frontmatter, if present.

        Read from the ``attachments`` list's ``size`` so the wire-ceiling check
        does not depend on a ``stat()`` for the common (recorded) case; falls back
        to ``None`` (→ the choke point stats the file) for a ref with no recorded size."""
        for entry in _entries(doc.frontmatter.get("attachments")):
            if str(entry.get("name") or "") == name:
                size: object = entry.get("size")
                return size if isinstance(size, int) else None
        return None

    @staticmethod
    def bytes_or_refuse(bin_path: Path, *, ref: str, name: str, limit: int = WIRE_BYTES_LIMIT) -> bytes:
        """Read ``bin_path``'s bytes, or refuse if over ``limit`` (the 1 MiB wire ceiling).

        The single byte-emitting choke point (surface-hardening F1 / D3): the
        ``attachment`` verb routes through it, so no binary over ``WIRE_BYTES_LIMIT``
        ever crosses the MCP wire; a job on the spoke passes the store cap. The ceiling
        decides on the **actual** on-disk size (``stat()``), never the frontmatter-
        recorded ``attachments[].size`` — a safety ceiling must not trust a mutable,
        out-of-band-editable field, and the ``stat()`` is free since we are about to
        read the file. Over the ceiling → ``AttachmentTooLargeError`` (``policy``)
        carrying size, limit, ref and name; ``(ref, name)`` is the durable handle.
        """
        size = bin_path.stat().st_size
        if size > limit:
            raise wire_too_large(size, limit, ref=ref, name=name)
        return bin_path.read_bytes()


def wire_too_large(size: int, limit: int, *, ref: str, name: str) -> AttachmentTooLargeError:
    """The refusal of attachment bytes over the wire ceiling (resource-retrieval)."""
    msg = f"attachment_too_large: {size} > {limit} bytes, the wire ceiling"
    return AttachmentTooLargeError(
        msg,
        hint='call `attachment` again with format="link" for its name, type and size',
        details={"size": size, "limit": limit, "boundary": "wire", "ref": ref, "name": name},
    )


__all__ = ["_MAX_ATTACHMENT_BYTES", "AttachmentEntry", "AttachmentStore", "choose", "prepare", "record", "recorded", "wire_too_large"]
