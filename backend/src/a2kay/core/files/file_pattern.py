"""file_pattern resolver — single source of truth for entity paths.

Per ADR 0012 D8, every surface (write, validate, watcher, reconcile) MUST resolve file
paths through this module. The engine is the shelf's ``path-pattern``: ``{name}`` and
``{name:<int-width>}`` placeholders, a width a minimum both ways, ``{*_path}`` spanning
folders, case-insensitive literals on the way back. This module is where a2kay reaches it,
so the import-linter contracts that name ``a2kay.core.files.file_pattern`` keep holding: outside
``core`` only the file storage resolves a pattern.

``PatternError`` is the engine's own; the file storage turns it into
``invalid_argument`` (``services.files.placement``).
"""

from __future__ import annotations

from path_pattern import PatternError, pattern_specificity, placeholders, resolve, reverse_match

__all__ = ["PatternError", "pattern_specificity", "placeholders", "resolve", "reverse_match"]
