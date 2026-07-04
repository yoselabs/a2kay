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
from pathlib import Path

from a2kay.core.typed_errors import ValidationError


def safe_attachment_name(name: str) -> str:
    """Reduce ``name`` to a safe bare basename, or raise ``invalid_attachment_name``.

    Rejects an empty name, ``.``/``..``, and any name still bearing a path
    separator after basename reduction (so ``a/b.txt``, ``../evil``, ``sub/x``
    and absolute paths never slip through as a "name"). Returns the clean
    basename otherwise.
    """
    if not name or name in {".", ".."}:
        raise ValidationError(f"invalid_attachment_name: {name!r}", details={"reason": "invalid_attachment_name"})
    # Any separator (``/`` on posix, ``\`` on Windows, or the platform sep) makes
    # this a path, not a name. Reject rather than silently taking the basename, so
    # a caller's intent to write elsewhere is refused loudly.
    if "/" in name or "\\" in name or os.sep in name or (os.altsep and os.altsep in name):
        raise ValidationError(f"invalid_attachment_name: {name!r}", details={"reason": "invalid_attachment_name"})
    base = Path(name).name
    if not base or base in {".", ".."}:
        raise ValidationError(f"invalid_attachment_name: {name!r}", details={"reason": "invalid_attachment_name"})
    return base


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
        raise ValidationError(
            f"attachment_out_of_bounds: {ref!r} escapes {root_resolved}",
            details={"reason": "attachment_out_of_bounds"},
        )
    return resolved


__all__ = ["resolve_within", "safe_attachment_name"]
