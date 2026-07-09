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
from managed_region import replace_region as _replace_region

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
    """Replace the managed projection region in ``body`` with ``region_content`` (D5).

    Idempotent + prose-preserving: an existing ``PROJECTION_START … PROJECTION_END``
    region has its contents replaced in place (prose above/below untouched); with no
    region yet, one is appended after the existing prose. Sentinels embedded in the
    converted content are neutralized first, so the region always has exactly one pair
    and a double projection (reactive + backstop) is safe by construction.

    The structural machinery is the marker-agnostic :func:`managed_region.replace_region`
    primitive; a2kay supplies its own sentinels + escape policy here.
    """
    return _replace_region(
        body,
        region_content,
        start_marker=PROJECTION_START,
        end_marker=PROJECTION_END,
        escape=_neutralize_sentinels,
    )


__all__ = [
    "PROJECTION_END",
    "PROJECTION_START",
    "project",
    "render_region",
    "replace_region",
]
