"""Projection backend seam + the machine-exclusive managed body region (D5/D8).

Projection turns a raw source attachment into an entity's markdown body. This
module is the thin, pure core the projection job (``bootstrap/jobs/project_attachment.py``)
calls:

- :func:`project` is the backend seam — today it wraps the local ``conversion``
  dispatch, but it is written as a single ``project(attachment_path)`` function so
  a remote/worker backend can slot in later without touching the job orchestration
  (D8 "keep a thin ``project(...)`` seam, no remote impl").
- :func:`replace_region` / :func:`render_region` own the **managed body region**:
  the projected markdown lives between explicit sentinels and is replaced whole on
  each run (idempotent), while human prose outside the sentinels is preserved
  (machine-exclusive; the region is owned by projection).

All functions are pure and I/O-free except :func:`project` (which reads the
attachment through the converter) — so the region machinery is unit-tested
directly, independent of the sandboxed job.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from convert_md import convert

if TYPE_CHECKING:
    from pathlib import Path

    from convert_md import ConversionResult

# Sentinels delimiting the machine-exclusive managed body region (D5). Kept as
# HTML comments so they are invisible in rendered Markdown (Obsidian, claude.ai)
# yet greppable and stable across re-projections.
PROJECTION_START = "<!-- a2kay:projection start -->"
PROJECTION_END = "<!-- a2kay:projection end -->"


def project(attachment_path: Path) -> ConversionResult:
    """Convert a raw source attachment to markdown (the backend seam, D8).

    Delegates to the opinionated ``conversion.convert`` dispatch (format-selected
    engine + fallback chain), which never raises — an unconvertible binary returns
    a ``failed`` :class:`ConversionResult`. The single indirection point a future
    remote/worker projection backend replaces without the job knowing.
    """
    return convert(attachment_path)


def render_stub_body(result: ConversionResult) -> str:
    """Prepend an Obsidian-compatible warning callout when fidelity != high.

    a2kay's presentation *policy* over convert-md's neutral result (ADR 0021):
    the package grades fidelity; a2kay decides how a low-fidelity result reads in
    the vault. Kept here (not in the package) so convert-md stays consumer-agnostic.
    """
    if result.fidelity == "high":
        return result.body_markdown
    lost = ", ".join(result.lost) if result.lost else "unknown"
    callout = f"> [!warning] Conversion fidelity: {result.fidelity}\n> - Lost: {lost}\n"
    return f"{callout}\n{result.body_markdown}"


def render_region(result: ConversionResult) -> str:
    """The managed-region body for a conversion result (D5 / attachment-pipeline).

    Reuses ``render_stub_body`` so a non-high-fidelity result leads with the
    Obsidian ``> [!warning]`` fidelity callout at the head of the region; a ``high``
    result is the plain converted markdown.
    """
    return render_stub_body(result)


def _neutralize_sentinels(content: str) -> str:
    """Defuse any managed-region sentinels embedded in projected content.

    The converted markdown comes from an untrusted attachment and may itself
    contain the literal sentinel comments (a2kay's own design docs do). Left as-is,
    an embedded ``PROJECTION_END`` would be found before the real terminator on the
    next :func:`replace_region`, corrupting the region. Break the token (insert
    ``(escaped)`` before ``-->``) so it can never re-match while staying legible;
    re-projection stays idempotent (an already-escaped marker holds no raw sentinel
    to re-escape).
    """
    return content.replace(PROJECTION_START, PROJECTION_START.replace(" -->", " (escaped) -->")).replace(
        PROJECTION_END, PROJECTION_END.replace(" -->", " (escaped) -->")
    )


def replace_region(body: str, region_content: str) -> str:
    """Replace the managed projection region in ``body`` with ``region_content``.

    Idempotent + prose-preserving (D5):

    - If ``body`` already contains a ``PROJECTION_START … PROJECTION_END`` region,
      its *contents* are replaced in place; everything outside the sentinels
      (human prose above and below) is left byte-for-byte intact.
    - If there is no region yet, one is appended after the existing prose.

    Any sentinel embedded in ``region_content`` itself is neutralized first, so the
    region always has exactly one start/end pair and cannot be corrupted by converted
    content that happens to contain the marker.

    Re-running with the same ``region_content`` yields identical output (the region
    is replaced, never stacked), so a double projection (reactive + backstop) is
    safe by construction.
    """
    block = f"{PROJECTION_START}\n{_neutralize_sentinels(region_content).rstrip(chr(10))}\n{PROJECTION_END}"
    start = body.find(PROJECTION_START)
    end = body.find(PROJECTION_END)
    if start != -1 and end != -1 and end > start:
        before = body[:start]
        after = body[end + len(PROJECTION_END) :]
        return f"{before}{block}{after}"
    # No region yet: append after the existing prose, separated by a blank line.
    if body == "":
        return f"{block}\n"
    return f"{body.rstrip(chr(10))}\n\n{block}\n"


__all__ = [
    "PROJECTION_END",
    "PROJECTION_START",
    "project",
    "render_region",
    "replace_region",
]
