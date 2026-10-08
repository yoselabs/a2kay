"""Path-safety helpers for entity attachments (entity-attachments, D-2).

Two pure, no-I/O guards, kept small and side-effect-free so they are trivially
testable and reusable at both enforcement points:

- ``safe_attachment_name`` — reduce an attachment name to a bare basename,
  rejecting empty / ``.`` / ``..`` / separator-bearing names before it is ever
  joined onto a filesystem path (the *attach* guard).
- ``resolve_within`` — resolve a reference against a root and refuse anything
  that escapes it (``..``-bearing or absolute), closing the download traversal
  (the *read* guard).

Both raise ``InvalidArgumentError`` (``invalid_argument``, ``kind="input"``) whose
``details.argument`` names the parameter at fault.
"""

from __future__ import annotations

import os
import unicodedata
from pathlib import Path

from a2kay.core.typed_errors import InvalidArgumentError

# Wire ceiling (surface-hardening F1). The store cap ``_MAX_ATTACHMENT_BYTES`` (100
# MiB, in ``_entity_attachments``) governs what may be *stored*; this smaller 1 MiB
# ceiling governs what may cross the MCP wire as inline bytes. A binary over this is
# refused by the single byte-emitting choke point (``AttachmentTooLargeError``); its
# ``kay://attachment/...`` resource_link is the durable handle for a future served-
# retrieval change. Two limits, related and legible: store-cap ≫ wire-ceiling.
WIRE_BYTES_LIMIT: int = 1 * 1024 * 1024

#: The most text one ``attachment(format="text")`` call returns, in whole lines
#: (attachment-text-reads): a window an agent reads, not a file it holds.
TEXT_PART_BYTES: int = 64 * 1024

#: The media types ``format="text"`` decodes, beside every ``text/*``.
TEXT_MEDIA_TYPES: frozenset[str] = frozenset({"application/json", "application/x-ndjson"})


_ATTACHMENT_URI_SCHEME = "kay://attachment/"


def attachment_uri(type_: str, id_: str, name: str) -> str:
    """Build the durable resource_link uri ``kay://attachment/{type}/{id}/{name}``.

    Parallel to the ``kay://entity/{type}/{id}`` resource; the resolved uri embeds
    the VALUES (bare ``type``/``id``), never the Python-local underscore spelling."""
    return f"{_ATTACHMENT_URI_SCHEME}{type_}/{id_}/{name}"


def parse_attachment_uri(uri: str) -> tuple[str, str, str]:
    """Parse ``kay://attachment/{type}/{id}/{name}`` into ``(type, id, name)``.

    Raises ``invalid_argument`` (``argument="uri"``) for a wrong scheme or a
    path that is not exactly ``type/id/name`` — the guard runs before any lookup."""
    if not uri.startswith(_ATTACHMENT_URI_SCHEME):
        msg = f"invalid_resource_uri: {uri!r}"
        raise InvalidArgumentError(msg, details={"argument": "uri", "value": uri})
    rest = uri[len(_ATTACHMENT_URI_SCHEME) :]
    parts = rest.split("/")
    if len(parts) != 3 or not all(parts):
        msg = f"invalid_resource_uri: {uri!r}"
        raise InvalidArgumentError(msg, details={"argument": "uri", "value": uri})
    type_, id_, name = parts
    return type_, id_, name


def safe_attachment_name(name: str) -> str:
    """Reduce ``name`` to a safe bare basename, or raise ``invalid_argument``.

    Rejects an empty name, ``.``/``..``, and any name still bearing a path
    separator after basename reduction (so ``a/b.txt``, ``../evil``, ``sub/x``
    and absolute paths never slip through as a "name"). Returns the clean
    basename otherwise.
    """
    if not name or name in {".", ".."}:
        msg = f"invalid_attachment_name: {name!r}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": name})
    # Any separator (``/`` on posix, ``\`` on Windows, or the platform sep) makes
    # this a path, not a name. Reject rather than silently taking the basename, so
    # a caller's intent to write elsewhere is refused loudly.
    if "/" in name or "\\" in name or os.sep in name or (os.altsep and os.altsep in name):
        msg = f"invalid_attachment_name: {name!r}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": name})
    base = Path(name).name
    if not base or base in {".", ".."}:
        msg = f"invalid_attachment_name: {name!r}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": name})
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
    (``..``-bearing or absolute-outside) raises ``invalid_argument`` (``argument="name"``) and
    reads nothing — this is the boundary check that closes the download traversal.
    """
    root_resolved = root.resolve()
    candidate = Path(ref)
    resolved = (candidate if candidate.is_absolute() else (root_resolved / candidate)).resolve()
    if not resolved.is_relative_to(root_resolved):
        msg = f"attachment_out_of_bounds: {ref!r} escapes {root_resolved}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": str(ref)})
    return resolved


def is_text_media(media_type: str | None) -> bool:
    """Whether ``format="text"`` may decode an attachment of ``media_type``."""
    return media_type is not None and (media_type.startswith("text/") or media_type in TEXT_MEDIA_TYPES)


def text_window(text: str, lines: str | None, *, budget: int = TEXT_PART_BYTES) -> tuple[str, int, int, int]:
    """``(window, first, last, total)``: the lines ``lines`` names (``"A-B"``, ``"A"`` for A on,
    line 1 when ``None``), cut to whole lines within ``budget`` UTF-8 bytes, one line at least."""
    all_lines = text.splitlines(keepends=True)
    total = len(all_lines)
    first, last = _range(lines, total)
    out: list[str] = []
    used = 0
    for line in all_lines[first - 1 : last]:
        size = len(line.encode("utf-8"))
        if out and used + size > budget:
            break
        out.append(line)
        used += size
    return "".join(out), first, first + len(out) - 1, total


def _range(lines: str | None, total: int) -> tuple[int, int]:
    if lines is None:
        return 1, total
    head, sep, tail = lines.strip().partition("-")
    try:
        first = int(head)
        last = int(tail) if sep else total
    except ValueError:
        first = last = 0
    if first < 1 or last < first or first > total:
        msg = f"invalid_argument: lines {lines!r} is no range of the attachment's {total} lines"
        raise InvalidArgumentError(
            msg,
            hint='lines="A-B", or "A" for line A to the end; lines count from 1',
            details={"argument": "lines", "value": lines, "line_count": total},
        )
    return first, min(last, total)


__all__ = [
    "TEXT_EXTENSIONS",
    "TEXT_MEDIA_TYPES",
    "TEXT_PART_BYTES",
    "WIRE_BYTES_LIMIT",
    "attachment_uri",
    "attachments_dir",
    "is_text_media",
    "is_text_name",
    "looks_binary",
    "name_collision",
    "parse_attachment_uri",
    "resolve_within",
    "safe_attachment_name",
    "text_window",
]
