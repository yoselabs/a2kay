"""Path-safety helpers for entity attachments (entity-attachments, D-2).

Two pure, no-I/O guards, kept small and side-effect-free so they are trivially
testable and reusable at both enforcement points:

- ``safe_attachment_name`` — reduce an attachment name to a bare basename,
  rejecting empty / ``.`` / ``..`` / separator-bearing names before it is ever
  joined onto a filesystem path (the *attach* guard).
- ``resolve_within`` — resolve a reference against a root and refuse anything
  that escapes it (``..``-bearing or absolute), closing the download traversal
  (the *read* guard).

Both raise ``ValidationError`` (``kind="input"``) carrying a ``details["reason"]``
matching the change's typed reasons, in the same style as ``id_exists`` /
``no_attachment`` elsewhere.
"""

from __future__ import annotations

import os
import unicodedata
from pathlib import Path

from a2kay.core.typed_errors import ValidationError

# Wire ceiling (surface-hardening F1). The store cap ``_MAX_ATTACHMENT_BYTES`` (100
# MiB, in ``_entity_attachments``) governs what may be *stored*; this smaller 1 MiB
# ceiling governs what may cross the MCP wire as inline bytes. A binary over this is
# refused by the single byte-emitting choke point (``AttachmentTooLargeError``); its
# ``kay://attachment/...`` resource_link is the durable handle for a future served-
# retrieval change. Two limits, related and legible: store-cap ≫ wire-ceiling.
WIRE_BYTES_LIMIT: int = 1 * 1024 * 1024


_ATTACHMENT_URI_SCHEME = "kay://attachment/"


def attachment_uri(type_: str, id_: str, name: str) -> str:
    """Build the durable resource_link uri ``kay://attachment/{type}/{id}/{name}``.

    Parallel to the ``kay://entity/{type}/{id}`` resource; the resolved uri embeds
    the VALUES (bare ``type``/``id``), never the Python-local underscore spelling."""
    return f"{_ATTACHMENT_URI_SCHEME}{type_}/{id_}/{name}"


def parse_attachment_uri(uri: str) -> tuple[str, str, str]:
    """Parse ``kay://attachment/{type}/{id}/{name}`` into ``(type, id, name)``.

    Raises ``ValidationError`` (``invalid_resource_uri``) for a wrong scheme or a
    path that is not exactly ``type/id/name`` — the guard runs before any lookup."""
    if not uri.startswith(_ATTACHMENT_URI_SCHEME):
        msg = f"invalid_resource_uri: {uri!r}"
        raise ValidationError(msg, details={"reason": "invalid_resource_uri"})
    rest = uri[len(_ATTACHMENT_URI_SCHEME) :]
    parts = rest.split("/")
    if len(parts) != 3 or not all(parts):
        msg = f"invalid_resource_uri: {uri!r}"
        raise ValidationError(msg, details={"reason": "invalid_resource_uri"})
    type_, id_, name = parts
    return type_, id_, name


def safe_attachment_name(name: str) -> str:
    """Reduce ``name`` to a safe bare basename, or raise ``invalid_attachment_name``.

    Rejects an empty name, ``.``/``..``, and any name still bearing a path
    separator after basename reduction (so ``a/b.txt``, ``../evil``, ``sub/x``
    and absolute paths never slip through as a "name"). Returns the clean
    basename otherwise.
    """
    if not name or name in {".", ".."}:
        msg = f"invalid_attachment_name: {name!r}"
        raise ValidationError(msg, details={"reason": "invalid_attachment_name"})
    # Any separator (``/`` on posix, ``\`` on Windows, or the platform sep) makes
    # this a path, not a name. Reject rather than silently taking the basename, so
    # a caller's intent to write elsewhere is refused loudly.
    if "/" in name or "\\" in name or os.sep in name or (os.altsep and os.altsep in name):
        msg = f"invalid_attachment_name: {name!r}"
        raise ValidationError(msg, details={"reason": "invalid_attachment_name"})
    base = Path(name).name
    if not base or base in {".", ".."}:
        msg = f"invalid_attachment_name: {name!r}"
        raise ValidationError(msg, details={"reason": "invalid_attachment_name"})
    # One spelling per name: macOS hands back decomposed accents, git and Linux compare bytes.
    return unicodedata.normalize("NFC", base)


# The extensions committed as ordinary git content; every other attachment goes through git
# LFS. One table feeds both the `.gitattributes` region and the write check, so what git
# does with a path and what the engine allows under that name cannot drift apart.
TEXT_EXTENSIONS: tuple[str, ...] = ("md", "txt", "csv", "tsv", "json", "yaml", "yml", "xml", "toml", "html", "htm", "ndjson")

_SNIFF_BYTES = 8192


def is_text_name(name: str) -> bool:
    """True when git commits ``name`` as ordinary content: its extension is a text one."""
    return Path(name).suffix.lower().lstrip(".") in TEXT_EXTENSIONS


def looks_binary(data: bytes) -> bool:
    """True when the first 8 KiB hold a NUL byte, the mark of a binary file."""
    return b"\x00" in data[:_SNIFF_BYTES]


def _fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def name_collision(existing: list[str], name: str) -> str | None:
    """The existing name ``name`` equals only after folding case and normalization, if any.

    An exact match is not a collision (it is an upsert). Two such names are one file on
    macOS and two in git, so the second is refused rather than silently overwriting.
    """
    if name in existing:
        return None
    folded = _fold(name)
    return next((present for present in existing if _fold(present) == folded), None)


def attachments_dir(entity_path: Path) -> Path:
    """The directory holding one entity's raw attachments (entity-attachments D-1).

    Derived from the entity's own on-disk layout: a container entity's file is
    ``{dir}/README.md`` → attachments live under ``{dir}/attachments``; a leaf
    entity's file is ``{stem}.md`` → attachments live in a sibling
    ``{stem}.attachments`` folder. Reading it off the path basename (README vs
    stem) keeps this correct regardless of the type's declared shape. Shared by the
    attachment store (write path) and the projection job (which reads the source
    attachment) so the layout has one definition.
    """
    if entity_path.stem == "README":
        return entity_path.parent / "attachments"
    return entity_path.parent / f"{entity_path.stem}.attachments"


def resolve_within(root: Path, ref: str | Path) -> Path:
    """Resolve ``ref`` under ``root`` and assert it stays inside, or raise.

    ``ref`` may be relative (joined onto ``root``) or absolute; either way the
    fully-resolved result MUST be inside the resolved ``root``. Anything escaping
    (``..``-bearing or absolute-outside) raises ``attachment_out_of_bounds`` and
    reads nothing — this is the boundary check that closes the download traversal.
    """
    root_resolved = root.resolve()
    candidate = Path(ref)
    resolved = (candidate if candidate.is_absolute() else (root_resolved / candidate)).resolve()
    if not resolved.is_relative_to(root_resolved):
        msg = f"attachment_out_of_bounds: {ref!r} escapes {root_resolved}"
        raise ValidationError(
            msg,
            details={"reason": "attachment_out_of_bounds"},
        )
    return resolved


__all__ = [
    "TEXT_EXTENSIONS",
    "WIRE_BYTES_LIMIT",
    "attachment_uri",
    "attachments_dir",
    "is_text_name",
    "looks_binary",
    "name_collision",
    "parse_attachment_uri",
    "resolve_within",
    "safe_attachment_name",
]
