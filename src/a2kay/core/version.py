"""Content-hash version tokens + optimistic-concurrency helpers (ADR 0020).

Every ``entity.read`` returns a ``version`` — a SHA-256 over the *canonicalized*
file. Canonicalization makes the token stable regardless of how the file
happens to be laid out on disk:

- frontmatter keys are sorted lexicographically (a reorder is not a change),
- line endings are normalized to LF,
- the body ends in exactly one trailing newline.

Writes pass that token back as ``version``. The write path recomputes the
current hash immediately before writing and proceeds only on a match; a stale
token is refused with ``version_conflict``, and the store adds the current entity
to the refusal so the caller can redo its edit. Nothing is written beside the
file: the caller's intended content goes nowhere but back to the caller. SHA-256 (stdlib) is chosen over xxhash for collision
resistance and zero extra dependency — the canonicalization, not the hash
function, is the load-bearing part.

The hash, the canonical form and the checked write are the shelf's ``any-frontmatter``;
a2kay keeps the partial-read token and turns the shelf's ``StaleVersionError`` into its
``version_conflict`` in one place (:func:`_conflict`).
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from any_frontmatter import (
    StaleVersionError,
    WriteOutcome,
    canonicalize,
    check_version,
    compute_version,
    version_of,
    version_of_file,
    write_checked,
)

from a2kay.core import frontmatter_io
from a2kay.core.typed_errors import VersionConflictError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.document import Document


def version_of_text(text: str) -> str:
    """Convenience: parse on-disk text then compute its version."""
    return compute_version(frontmatter_io.parse(text))


#: What a read that showed less than the whole body adds to its version (update-edits-body):
#: a body sent back with it would delete the parts the read did not show.
PARTIAL = "~part"


def partial(version: str) -> str:
    """What a read that did not show the whole body hands out for ``version``: a sealed token.

    Not ``version`` plus a suffix: stripping the suffix gave the real version, and a whole-body
    replace sent with it deleted every section the read had not shown (mcp-feedback r3 W5). The
    token names the version only to the server, through :func:`unseal`.
    """
    if version.endswith(PARTIAL):
        return version
    return hashlib.sha256(f"part:{version}".encode()).hexdigest() + PARTIAL


def unseal(given: str, current: str) -> str:
    """``current`` when ``given`` is the partial token of it, else ``given`` as sent (stale or
    plain): a stale token then fails the version check like any stale version."""
    return current if given.endswith(PARTIAL) and partial(current) == given else given


def split_partial(version: str) -> tuple[str, bool]:
    """``(the version without its partial mark, whether it was marked partial)``."""
    if version.endswith(PARTIAL):
        return version[: -len(PARTIAL)], True
    return version, False


def _conflict(exc: StaleVersionError) -> VersionConflictError:
    """The one place the shelf's stale version becomes a2kay's ``version_conflict``."""
    return VersionConflictError(str(exc), details={"expected": exc.expected, "actual": exc.actual})


def check_precondition(path: Path, if_version: str | None, *, force: bool = False) -> None:
    """Raise ``version_conflict`` unless the file at ``path`` is still at ``if_version`` (ADR 0020).

    For ``delete`` and ``move``, which change a file's existence or location and have no
    document to merge: the same code, ``policy`` kind and ``retryable`` flag as a write's
    refusal, so a client matching on the error gets one answer whichever verb it called.
    ``details`` carries ``expected``/``actual``; the store adds the entity as it is now.
    """
    if force or if_version is None:
        return
    try:
        check_version(path, if_version)
    except StaleVersionError as exc:
        raise _conflict(exc) from exc


def write_with_precondition(
    path: Path,
    *,
    merge: Callable[[Document], Document],
    if_version: str | None = None,
    force: bool = False,
    retries: int = 2,
) -> WriteOutcome:
    """Write ``merge(current)`` under an optional version precondition (ADR 0020).

    ``force`` or no ``if_version`` writes unconditionally (last-write-wins); a stale
    ``if_version`` raises ``version_conflict`` and leaves the file untouched. A writer that
    slips in between the read and the rename is retried up to ``retries`` times.
    """
    try:
        return write_checked(path, merge=merge, expected=None if force else if_version, retries=retries)
    except StaleVersionError as exc:
        raise _conflict(exc) from exc


__all__ = [
    "PARTIAL",
    "WriteOutcome",
    "canonicalize",
    "check_precondition",
    "compute_version",
    "partial",
    "split_partial",
    "unseal",
    "version_of",
    "version_of_file",
    "version_of_text",
    "write_with_precondition",
]
