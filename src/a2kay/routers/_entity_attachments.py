"""Raw-attachment helpers for :class:`a2kay.routers.entity.EntityRouter`.

Split out of ``entity.py`` (module SLOC budget) — the generic ``0..N`` raw
attachment model (entity-attachments, D-1/D-2/D-3): store bytes under the
entity's own directory, record ``{name, media_type, size, role}`` in its
``attachments`` frontmatter, and pick + boundary-check an attachment on download.

``AttachmentHelpers`` is a mixin: it relies on the attributes/methods the
concrete ``EntityRouter`` provides (``_vault``, ``_search_update``), declared
below for typing.

Bytes enter only by a path the server reads itself (``_read_ingest_file``, fed by
``create``/``update``'s ``file_path``) or by an internal caller handing ``_attach``
bytes directly (the drop-directory adopt-sweep). There is no public inline-bytes
ingress: an LLM caller cannot produce raw bytes, and the old ``file: bytes`` param
silently UTF-8-encoded a path string and stored it as the file's content
(attachment-ingestion §1, ADR 0034 clause 5).
"""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core import attachments as att
from a2kay.core import frontmatter_io
from a2kay.core.attachments import WIRE_BYTES_LIMIT
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import AttachmentTooLargeError, NoAttachmentError, NotFoundError, ValidationError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

# On-disk store cap. The vault's real sidecars run to ~155 MB call recordings and
# genome VCFs, which the previous 100 MiB cap refused outright — so 1 GiB, permissive
# but finite (attachment-ingestion §7 / design D10). A payload exceeding this fails
# `attachment_too_large` before any byte is written.
#
# Distinct from `WIRE_BYTES_LIMIT` (1 MiB) and deliberately so: this governs what may
# land on disk, the wire ceiling what may cross the MCP wire. An attachment between
# the two still stores fine and simply refuses to stream, returning a resource_link.
_MAX_ATTACHMENT_BYTES: int = 1024 * 1024 * 1024

# Media-type allowlist. Permissive for the KB's real types (audio, images, pdf,
# office docs, text, json) — everything else is refused `attachment_type_not_allowed`.
# Wildcard prefixes (`audio/`) match by family; exact strings match the type whole.
_ALLOWED_MEDIA_PREFIXES: tuple[str, ...] = ("audio/", "image/", "text/", "video/")
_ALLOWED_MEDIA_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "application/json",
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
    can refuse an unrecognized binary rather than silently accepting it."""
    if declared:
        return declared
    guessed, _enc = mimetypes.guess_type(name)
    return guessed or "application/octet-stream"


def _media_type_allowed(media_type: str) -> bool:
    return media_type in _ALLOWED_MEDIA_TYPES or media_type.startswith(_ALLOWED_MEDIA_PREFIXES)


class AttachmentHelpers:
    """Raw-attachment store/record/select helpers shared by EntityRouter's verbs."""

    # Provided by the concrete EntityRouter (declared here for the mixin's types).
    # ``_search_update`` is annotated (not defined) so the mixin type-checks without
    # redeclaring the concrete method (which would be a private-name collision).
    _vault: Path
    if TYPE_CHECKING:
        _search_update: Callable[..., None]
        _existing_path: Callable[[str, str], Path]

    @staticmethod
    def _read_ingest_file(file_path: str) -> tuple[bytes, str]:
        """Read a local file for ingest; return ``(bytes, default_attachment_name)``.

        Both guards fire BEFORE the file is opened, which is the whole point
        (attachment-ingestion §2 / design D3):

        * ``is_file()`` — a directory, a FIFO, or a device node is refused
          ``attachment_not_a_file``. Reading a FIFO would block the server forever.
        * ``stat().st_size`` — over the store cap is refused ``attachment_too_large``
          without the bytes ever entering memory. ``_attach``'s ``len(file)`` check
          stays as a belt-and-braces guard for the internal callers that hand it
          bytes directly (the adopt-sweep), but it is far too late for a 20 GB path.

        The returned default name is the path's basename; the caller may override it
        with an explicit ``attachment_name``. Both are then sanitized by ``_attach``.
        """
        src = Path(file_path)
        if not src.is_file():
            msg = f"attachment_not_a_file: {file_path}"
            raise ValidationError(
                msg,
                details={"reason": "attachment_not_a_file"},
            )
        size = src.stat().st_size
        if size > _MAX_ATTACHMENT_BYTES:
            msg = f"attachment_too_large: {size} > {_MAX_ATTACHMENT_BYTES}"
            raise ValidationError(
                msg,
                details={"reason": "attachment_too_large"},
            )
        return src.read_bytes(), src.name

    def _attachments_dir(self, entity_path: Path) -> Path:
        """Directory that holds an entity's raw attachments (D-1).

        Thin wrapper over the shared :func:`a2kay.core.attachments.attachments_dir`
        so the store (write) and the projection job (read) resolve the same layout.
        """
        return att.attachments_dir(entity_path)

    def _attach(self, entity_path: Path, *, file: bytes, attachment_name: str, media_type: str | None, role: str) -> None:
        """Store ``file`` as a raw attachment of the entity at ``entity_path`` and
        record ``{name, media_type, size, role}`` in its ``attachments`` frontmatter.

        Every guard fires BEFORE any byte is written: the name is sanitized to a
        bare basename (``invalid_attachment_name``); the payload is size-capped
        (``attachment_too_large``); its media type is allowlist-checked
        (``attachment_type_not_allowed``); and the computed storage path is asserted
        to be inside the entity's attachments directory (``attachment_out_of_bounds``)
        before the directory is even created. No conversion, no stub.
        """
        name = att.safe_attachment_name(attachment_name)
        if len(file) > _MAX_ATTACHMENT_BYTES:
            msg = f"attachment_too_large: {len(file)} > {_MAX_ATTACHMENT_BYTES}"
            raise ValidationError(
                msg,
                details={"reason": "attachment_too_large"},
            )
        resolved_media_type = _resolve_media_type(name, media_type)
        if not _media_type_allowed(resolved_media_type):
            msg = f"attachment_type_not_allowed: {resolved_media_type}"
            raise ValidationError(
                msg,
                details={"reason": "attachment_type_not_allowed"},
            )
        store_dir = self._attachments_dir(entity_path)
        # Assert-within the entity's attachments dir before touching the filesystem.
        target = att.resolve_within(store_dir, name)
        store_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(file)

        doc = frontmatter_io.read(entity_path)
        entries = list(doc.frontmatter.get("attachments") or [])
        entry = {"name": name, "media_type": resolved_media_type, "size": len(file), "role": role}
        # Upsert by name, in place. Appending blindly poisons the entity: a second
        # entry under one name makes `_select_attachment` see two candidates, so every
        # name-less `download` afterwards fails `ambiguous_attachment`. Idempotent
        # re-ingest is also a precondition for the adopt-sweep, which re-sees each
        # file on every tick.
        for i, existing in enumerate(entries):
            if str(existing.get("name") or "") == name:
                entries[i] = entry
                break
        else:
            entries.append(entry)
        new_fm = {**doc.frontmatter, "attachments": entries}
        frontmatter_io.write(entity_path, Document(frontmatter=new_fm, body=doc.body))
        self._search_update(changed=[str(entity_path.relative_to(self._vault))])

    def _select_attachment(self, type_: str, id_: str, doc: Document, path: Path, name: str | None) -> tuple[str, str, str | None]:
        """Pick one attachment ref (vault-relative) + its name/media_type.

        Reads the new ``attachments`` list; folds in the legacy single
        ``attachment`` field (old upload stubs) as one more candidate so existing
        entities still download. Enforces the name/sole/ambiguous rules (D-3).
        Returns ``(name, ref, media_type)``; the ref is not yet boundary-checked —
        the caller does that via ``resolve_within(vault_root, ref)``.
        """
        store_dir = self._attachments_dir(path)
        candidates: list[tuple[str, str, str | None]] = []
        for entry in doc.frontmatter.get("attachments") or []:
            att_name = str(entry.get("name") or "")
            if not att_name:
                continue
            rel = str((store_dir / att_name).relative_to(self._vault))
            candidates.append((att_name, rel, entry.get("media_type")))
        legacy = doc.frontmatter.get("attachment")
        if legacy:
            legacy_ref = str(legacy)
            # Legacy refs are stored relative to the entity file's parent; keep them
            # as an absolute-ish path so a hostile `..` reference still resolves (and
            # is then refused) rather than being silently basenamed.
            legacy_abs = (path.parent / legacy_ref).as_posix()
            candidates.append((Path(legacy_ref).name, legacy_abs, None))

        if not candidates:
            msg = f"no_attachment: {type_}/{id_}"
            raise NoAttachmentError(msg, details={"reason": "no_attachment"})
        if name is not None:
            for cand in candidates:
                if cand[0] == name:
                    return cand
            msg = f"no_attachment: {type_}/{id_} name={name!r}"
            raise NoAttachmentError(msg, details={"reason": "no_attachment"})
        if len(candidates) > 1:
            msg = f"ambiguous_attachment: {type_}/{id_} has {len(candidates)} attachments"
            raise ValidationError(
                msg,
                details={"reason": "ambiguous_attachment"},
            )
        return candidates[0]

    def _locate_attachment(self, type_: str, id_: str, name: str | None) -> tuple[str, Path, str | None, str, int | None]:
        """Resolve + boundary-check one attachment; the shared path for both retrieval verbs.

        Returns ``(chosen_name, bin_path, media_type, uri, stored_size)``. The
        ``resolve_within`` vault-boundary check runs BEFORE any read (refusing an
        escaping ref with ``attachment_out_of_bounds``); a missing binary raises
        ``NotFoundError``. Shared by ``download`` and ``fetch_resource`` so the
        boundary check and ceiling live on one code path (surface-hardening F1)."""
        path = self._existing_path(type_, id_)
        doc = frontmatter_io.read(path)
        chosen_name, ref, media_type = self._select_attachment(type_, id_, doc, path, name)
        bin_path = att.resolve_within(self._vault, ref)
        if not bin_path.is_file():
            msg = f"attachment binary missing: {ref}"
            raise NotFoundError(msg)
        return chosen_name, bin_path, media_type, att.attachment_uri(type_, id_, chosen_name), self._stored_size(doc, chosen_name)

    @staticmethod
    def _stored_size(doc: Document, name: str) -> int | None:
        """The recorded byte size of attachment ``name`` from frontmatter, if present.

        Read from the ``attachments`` list's ``size`` so the wire-ceiling check
        does not depend on a ``stat()`` for the common (recorded) case; falls back
        to ``None`` (→ the choke point stats the file) for legacy/unrecorded refs."""
        entries: Sequence[Any] = doc.frontmatter.get("attachments") or []
        for entry in entries:
            if str(entry.get("name") or "") == name:
                size: object = entry.get("size")
                return size if isinstance(size, int) else None
        return None

    @staticmethod
    def _bytes_or_refuse(bin_path: Path, *, uri: str) -> bytes:
        """Read ``bin_path``'s bytes, or refuse if over the 1 MiB wire ceiling.

        The single byte-emitting choke point (surface-hardening F1 / D3): both
        ``download(format="bytes")`` and ``fetch_resource`` route through it, so no
        binary over ``WIRE_BYTES_LIMIT`` ever crosses the MCP wire. The ceiling
        decides on the **actual** on-disk size (``stat()``), never the frontmatter-
        recorded ``attachments[].size`` — a safety ceiling must not trust a mutable,
        out-of-band-editable field, and the ``stat()`` is free since we are about to
        read the file. Over the ceiling → ``AttachmentTooLargeError`` (``policy``)
        carrying size/limit/uri/hint; the resource_link is the durable handle for
        out-of-band retrieval.
        """
        size = bin_path.stat().st_size
        if size > WIRE_BYTES_LIMIT:
            msg = f"attachment_too_large_for_wire: {size} > {WIRE_BYTES_LIMIT}"
            raise AttachmentTooLargeError(
                msg,
                details={
                    "reason": "attachment_too_large_for_wire",
                    "size": size,
                    "limit": WIRE_BYTES_LIMIT,
                    "uri": uri,
                    "hint": 'use format="link" + out-of-band retrieval (served retrieval is deferred)',
                },
            )
        return bin_path.read_bytes()


__all__ = ["_MAX_ATTACHMENT_BYTES", "AttachmentHelpers"]
