"""Content-hash version tokens + optimistic-concurrency helpers (ADR 0020).

Every ``entity.read`` returns a ``version`` — the first 8 hex of a SHA-256 over the
*canonicalized* file (the shelf computes the whole hash; a2kay cuts it here, at its boundary,
so a token costs an agent a few tokens, not ~36). Canonicalization makes the token stable regardless of how the file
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
from typing import TYPE_CHECKING, cast

import any_frontmatter
from any_frontmatter import (
    StaleVersionError,
    WriteOutcome,
    canonicalize,
    write_checked,
)

from a2kay.core.files import frontmatter_io
from a2kay.core.typed_errors import VersionConflictError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from a2kay.core.files.document import Document


#: How many hex characters of the shelf's hash a2kay hands out and accepts as a version.
SHORT = 8


def _blind(frontmatter: Mapping[str, object]) -> Mapping[str, object]:
    """``frontmatter`` without the projection state of its attachments.

    A projection is written by the server seconds after the write that attached the file, so a
    version that counted it would be stale the moment the caller got it: the first write sent with
    the version a create returned always conflicted. What a version names is what an agent wrote."""
    held = frontmatter.get("attachments")
    if not isinstance(held, list):
        return frontmatter
    kept = [
        {k: v for k, v in cast("dict[object, object]", e).items() if k != "projection"} if isinstance(e, dict) else e
        for e in cast("list[object]", held)
    ]
    return {**frontmatter, "attachments": kept}


def _full(doc: Document) -> str:
    """The shelf's whole hash of ``doc`` as it is on disk: projection state included."""
    return any_frontmatter.compute_version(doc)


def compute_version(doc: Document) -> str:
    """The version of ``doc``: the first :data:`SHORT` hex of the shelf's hash of what an agent wrote."""
    return version_of(doc.frontmatter, doc.body)


def version_of(frontmatter: Mapping[str, object], body: str) -> str:
    """The version of a frontmatter mapping plus a body: :data:`SHORT` hex."""
    return any_frontmatter.version_of(_blind(frontmatter), body)[:SHORT]


def version_of_file(path: Path) -> str:
    """The version of the file at ``path``: :data:`SHORT` hex."""
    return compute_version(any_frontmatter.read(path))


def version_of_text(text: str) -> str:
    """Convenience: parse on-disk text then compute its version."""
    return compute_version(frontmatter_io.parse(text))


def _expected(path: Path, given: str) -> str:
    """What the shelf must compare the file to: the whole hash when ``given`` is the short form of
    the file's current version. Anything else (stale, or a long form, which a write refuses) becomes
    a value no hash equals, so it fails the check like any stale version."""
    if len(given) == SHORT:
        try:
            doc = any_frontmatter.read(path)
        except FileNotFoundError:
            return f"!{given}"
        if compute_version(doc) == given:
            return _full(doc)
    return f"!{given}"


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
    return hashlib.sha256(f"part:{version}".encode()).hexdigest()[:SHORT] + PARTIAL


def unseal(given: str, current: str) -> str:
    """``current`` when ``given`` is the partial token of it, else ``given`` as sent (stale or
    plain): a stale token then fails the version check like any stale version."""
    return current if given.endswith(PARTIAL) and partial(current) == given else given


def split_partial(version: str) -> tuple[str, bool]:
    """``(the version without its partial mark, whether it was marked partial)``."""
    if version.endswith(PARTIAL):
        return version[: -len(PARTIAL)], True
    return version, False


def _conflict(exc: StaleVersionError, path: Path) -> VersionConflictError:
    """The one place the shelf's stale version becomes a2kay's ``version_conflict``."""
    expected = exc.expected.removeprefix("!")
    try:
        actual = version_of_file(path) if exc.actual is not None else None
    except FileNotFoundError:
        actual = None
    return VersionConflictError(str(exc), details={"expected": expected, "actual": actual})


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
        any_frontmatter.check_version(path, _expected(path, if_version))
    except StaleVersionError as exc:
        raise _conflict(exc, path) from exc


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
        expected = None if force or if_version is None else _expected(path, if_version)
        return write_checked(path, merge=merge, expected=expected, retries=retries)
    except StaleVersionError as exc:
        raise _conflict(exc, path) from exc


__all__ = [
    "PARTIAL",
    "SHORT",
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
