"""Path-safety helpers for entity attachments (entity-attachments, D-2).

The name and path checks, the binary sniff and the twin check are the shelf's
``any-file``; this module is a2kay's seam over it, and holds a2kay's own rules (the
text-extension table that decides git LFS, the layout, the ``kay://`` uri, the limits).
Two guards, at both enforcement points:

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

from pathlib import Path

import any_file
from any_file import is_text_media, looks_binary, name_collision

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
    try:
        # NFC: one spelling per name — macOS hands back decomposed accents, git compares bytes.
        return any_file.safe_name(name)
    except any_file.UnsafeNameError as exc:
        msg = f"invalid_attachment_name: {name!r}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": name}) from exc


# The extensions committed as ordinary git content; every other attachment goes through git
# LFS. One table feeds both the `.gitattributes` region and the write check, so what git
# does with a path and what the engine allows under that name cannot drift apart.
TEXT_EXTENSIONS: tuple[str, ...] = ("md", "txt", "csv", "tsv", "json", "yaml", "yml", "xml", "toml", "html", "htm", "ndjson")


def is_text_name(name: str) -> bool:
    """True when git commits ``name`` as ordinary content: its extension is a text one."""
    return Path(name).suffix.lower().lstrip(".") in TEXT_EXTENSIONS


def projection_name(name: str) -> str:
    """The file an attachment's projection is written to, beside it: ``{name}.md`` (ADR 0054)."""
    return f"{name}.md"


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
    try:
        return any_file.resolve_within(root, ref)
    except any_file.PathEscapeError as exc:
        msg = f"attachment_out_of_bounds: {ref!r} escapes {root.resolve()}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": str(ref)}) from exc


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
    "TEXT_PART_BYTES",
    "WIRE_BYTES_LIMIT",
    "attachment_uri",
    "attachments_dir",
    "is_text_media",
    "is_text_name",
    "looks_binary",
    "name_collision",
    "parse_attachment_uri",
    "projection_name",
    "resolve_within",
    "safe_attachment_name",
    "text_window",
]
