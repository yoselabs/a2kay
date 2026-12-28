from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from convert_md import convert, select_engine

from a2kay.core.entity import AttachmentEntry, AttachmentProjection
from a2kay.core.vault.attachments import is_text_media

if TYPE_CHECKING:
    from convert_md import ConversionResult


def converts(name: str) -> bool:
    return select_engine(Path(name)) is not None


def initial(name: str, media_type: str) -> AttachmentProjection | None:
    if converts(name):
        return AttachmentProjection(status="pending")
    if is_text_media(media_type):
        return None
    return AttachmentProjection(status="none", reason="no_converter")


_PROSE = frozenset({"text/markdown", "text/plain"})


def readable(folder: Path, entry: AttachmentEntry) -> str | None:
    projection = entry.projection
    if projection is not None:
        name = projection.file if projection.status == "done" else None
    else:
        name = entry.name if entry.media_type in _PROSE else None
    if name is None:
        return None
    try:
        return (folder / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def project(attachment_path: Path) -> ConversionResult:
    return convert(attachment_path, env=os.environ)


def render(result: ConversionResult) -> str:
    if result.fidelity == "high":
        return result.body_markdown
    lost = ", ".join(result.lost) if result.lost else "unknown"
    callout = f"> [!warning] Conversion fidelity: {result.fidelity}\n> - Lost: {lost}\n"
    return f"{callout}\n{result.body_markdown}"


__all__ = ["converts", "initial", "project", "readable", "render"]
