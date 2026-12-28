"""Projection: the Markdown mirror of one attachment, whatever entity holds it (ADR 0054).

Every attachment a converter can read gets a projection file beside it (``{name}.md`` in
the same attachments folder), written by the ``project-attachment`` job, never by an agent.
Which attachments project is decided here, by the file's format, and by nothing about the
entity's kind: a doc's deck, a source's PDF and an inbox item's dropped file are projected
the same way.

- :func:`initial` is what a newly stored attachment's manifest entry records: ``pending``
  for a format a converter reads, ``none`` for a binary nothing reads, nothing at all for a
  text file, which reads as itself.
- :func:`project` is the backend seam: today the shelf's ``convert-md`` dispatch, a single
  function so a remote converter can replace it without the job knowing.
- :func:`render` is a2kay's presentation policy over the converter's neutral result: a
  result below ``high`` fidelity opens with a warning callout naming what was lost.
"""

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
    """Whether a converter reads a file called ``name``: it is chosen by the file's format."""
    return select_engine(Path(name)) is not None


def initial(name: str, media_type: str) -> AttachmentProjection | None:
    """The projection a newly stored attachment records, before the job has run."""
    if converts(name):
        return AttachmentProjection(status="pending")
    if is_text_media(media_type):
        return None
    return AttachmentProjection(status="none", reason="no_converter")


#: The text attachments that read as prose, and so are searched as they are: a transcript, notes.
#: A CSV or JSON file is data, read in windows but not searched.
_PROSE = frozenset({"text/markdown", "text/plain"})


def readable(folder: Path, entry: AttachmentEntry) -> str | None:
    """The text search reads for one attachment in ``folder``: its projection once written, or the
    file itself when it is prose. ``None`` when it has neither, or the file is not there."""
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
    """Convert one attachment to Markdown (the backend seam).

    ``convert-md`` never raises: a file it cannot read returns a ``failed`` result.
    """
    return convert(attachment_path, env=os.environ)


def render(result: ConversionResult) -> str:
    """The projection file's text: the converted Markdown, behind an Obsidian warning callout
    when the fidelity is not ``high``."""
    if result.fidelity == "high":
        return result.body_markdown
    lost = ", ".join(result.lost) if result.lost else "unknown"
    callout = f"> [!warning] Conversion fidelity: {result.fidelity}\n> - Lost: {lost}\n"
    return f"{callout}\n{result.body_markdown}"


__all__ = ["converts", "initial", "project", "readable", "render"]
