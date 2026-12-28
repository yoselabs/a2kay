from __future__ import annotations

from pathlib import Path

import any_file
from any_file import is_text_media, looks_binary, name_collision

from a2kay.core.typed_errors import InvalidArgumentError

WIRE_BYTES_LIMIT: int = 1 * 1024 * 1024

TEXT_PART_BYTES: int = 64 * 1024


_ATTACHMENT_URI_SCHEME = "kay://attachment/"


def attachment_uri(type_: str, id_: str, name: str) -> str:
    return f"{_ATTACHMENT_URI_SCHEME}{type_}/{id_}/{name}"


def parse_attachment_uri(uri: str) -> tuple[str, str, str]:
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
    try:
        return any_file.safe_name(name)
    except any_file.UnsafeNameError as exc:
        msg = f"invalid_attachment_name: {name!r}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": name}) from exc


TEXT_EXTENSIONS: tuple[str, ...] = ("md", "txt", "csv", "tsv", "json", "yaml", "yml", "xml", "toml", "html", "htm", "ndjson")


def is_text_name(name: str) -> bool:
    return Path(name).suffix.lower().lstrip(".") in TEXT_EXTENSIONS


def projection_name(name: str) -> str:
    return f"{name}.md"


def attachments_dir(entity_path: Path) -> Path:
    if entity_path.stem == "README":
        return entity_path.parent / "attachments"
    return entity_path.parent / f"{entity_path.stem}.attachments"


def resolve_within(root: Path, ref: str | Path) -> Path:
    try:
        return any_file.resolve_within(root, ref)
    except any_file.PathEscapeError as exc:
        msg = f"attachment_out_of_bounds: {ref!r} escapes {root.resolve()}"
        raise InvalidArgumentError(msg, details={"argument": "name", "value": str(ref)}) from exc


def text_window(text: str, lines: str | None, *, budget: int = TEXT_PART_BYTES) -> tuple[str, int, int, int]:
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
