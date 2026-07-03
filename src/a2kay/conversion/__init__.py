"""Opinionated per-format conversion (ADR 0021 / R142).

Public surface: ``convert(path)`` runs the dispatch table + fallback chain and
always returns a :class:`ConversionResult` (never raises). ``render_stub_body``
prepends the inline fidelity callout for non-``high`` results.
"""

from __future__ import annotations

from a2kay.conversion.base import ConversionEngine, ConversionError, ConversionResult, Fidelity
from a2kay.conversion.dispatch import convert, fallback_chain_for, select_engine


def render_stub_body(result: ConversionResult) -> str:
    """Prepend an Obsidian-compatible warning callout when fidelity != high."""
    if result.fidelity == "high":
        return result.body_markdown
    lost = ", ".join(result.lost) if result.lost else "unknown"
    callout = f"> [!warning] Conversion fidelity: {result.fidelity}\n> - Lost: {lost}\n"
    return f"{callout}\n{result.body_markdown}"


__all__ = [
    "ConversionEngine",
    "ConversionError",
    "ConversionResult",
    "Fidelity",
    "convert",
    "fallback_chain_for",
    "render_stub_body",
    "select_engine",
]
