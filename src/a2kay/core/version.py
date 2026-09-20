"""Content-hash version tokens + optimistic-concurrency helpers (ADR 0020).

Every ``entity.read`` returns a ``version`` — a SHA-256 over the *canonicalized*
file. Canonicalization makes the token stable regardless of how the file
happens to be laid out on disk:

- frontmatter keys are sorted lexicographically (a reorder is not a change),
- line endings are normalized to LF,
- the body ends in exactly one trailing newline.

Writes may pass that token back as ``if_version``. The write path recomputes
the current hash immediately before writing and proceeds only on a match;
otherwise it retries, and finally writes a conflict file rather than clobbering
the canonical file. SHA-256 (stdlib) is chosen over xxhash for collision
resistance and zero extra dependency — the canonicalization, not the hash
function, is the load-bearing part.

This module is pure (no router/IO state) so the same token is computed
identically by the read path, the write precondition, and any test.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from a2kay.core import frontmatter_io
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import VersionConflictError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _canonical_frontmatter(frontmatter: dict[str, Any]) -> str:
    """Deterministic frontmatter rendering: JSON, recursively key-sorted.

    ``default=str`` handles YAML-parsed dates/datetimes and any non-JSON scalar,
    so two files that differ only in key order or quoting hash identically.
    """
    return json.dumps(frontmatter, sort_keys=True, ensure_ascii=False, default=str)


def _canonical_body(body: str) -> str:
    """Normalize line endings to LF and end with exactly one trailing newline."""
    normalized = body.replace("\r\n", "\n").replace("\r", "\n")
    return normalized.rstrip("\n") + "\n"


def canonicalize(doc: Document) -> str:
    """Return the canonical string form of ``doc`` (frontmatter + body)."""
    return _canonical_frontmatter(doc.frontmatter) + "\n" + _canonical_body(doc.body)


def compute_version(doc: Document) -> str:
    """SHA-256 hex digest of ``doc``'s canonical form."""
    return hashlib.sha256(canonicalize(doc).encode("utf-8")).hexdigest()


def version_of_text(text: str) -> str:
    """Convenience: parse on-disk text then compute its version."""
    return compute_version(frontmatter_io.parse(text))


def version_of_file(path: Path) -> str:
    """Compute the current version of the file at ``path``."""
    return compute_version(frontmatter_io.read(path))


def conflict_path(base: Path, *, who: str, when_iso: str) -> Path:
    """Build the sibling conflict-file path ``<stem>.conflict.<iso>.<who>.md``.

    ``when_iso`` is a filesystem-safe ISO-8601 UTC stamp (colons replaced with
    dashes) supplied by the caller, so this stays pure/testable.
    """
    safe_iso = when_iso.replace(":", "-")
    safe_who = who.replace("/", "_")
    return base.with_name(f"{base.stem}.conflict.{safe_iso}.{safe_who}{base.suffix}")


@dataclass(frozen=True)
class WriteOutcome:
    """Result of a precondition-guarded write."""

    path: Path
    version: str  # new canonical version after the write


_STALE_HINT = "re-read the entity and retry with the fresh version, or pass force=true"


def check_precondition(path: Path, if_version: str | None, *, force: bool = False) -> None:
    """Raise unless the file at ``path`` is still at ``if_version`` (ADR 0020).

    The read-only half of the precondition, for the verbs that change a file's
    existence or location rather than its content — ``delete`` and ``move``. They
    have no intended document to merge, so :func:`write_with_precondition` does not
    fit; what they share with it is the *answer*, and that is what this makes one
    thing: the same error type, the same ``policy`` kind on the wire envelope, and
    the same ``retryable`` flag a self-correcting client reads. Both verbs used to
    hand-roll the check and raise a ``ValidationError`` (kind ``input``, not
    retryable) whose message said ``version_mismatch`` while its ``details`` said
    ``version_conflict`` — so a client matching on the error type got a different
    answer depending on which verb it had called, and the optimistic-concurrency
    spec names all three as returning ``version_conflict``.

    No conflict file, and no retry: there is no caller content to park beside the
    canonical file, and nothing to re-merge against a fresher base. ``details``
    therefore carries ``expected``/``actual`` and no ``conflict_path``.
    """
    if force or if_version is None:
        return
    current = version_of_file(path)
    if current == if_version:
        return
    msg = f"version conflict on {path.name}"
    raise VersionConflictError(
        msg,
        retryable=True,
        hint=_STALE_HINT,
        details={"expected": if_version, "actual": current},
    )


def write_with_precondition(
    path: Path,
    *,
    merge: Callable[[Document], Document],
    if_version: str | None = None,
    force: bool = False,
    who: str = "unknown",
    when_iso: str = "",
    retries: int = 2,
) -> WriteOutcome:
    """Write with an optional ``if_version`` precondition (ADR 0020).

    ``merge`` receives the current on-disk :class:`Document` (or an empty one if
    the file does not exist) and returns the :class:`Document` to write — so a
    retry re-reads and re-merges against the freshest base.

    - ``force`` or no ``if_version`` → merge + write unconditionally (last-write-wins).
    - precondition matches → merge + write, return the new version.
    - precondition stale after ``retries`` re-reads → write the caller's intended
      content to a sibling conflict file and raise :class:`VersionConflictError`;
      the canonical file is left untouched.
    """

    def _read_current() -> tuple[Document, str | None]:
        if path.exists():
            doc = frontmatter_io.read(path)
            return doc, compute_version(doc)
        return Document(frontmatter={}, body=""), None

    if force or if_version is None:
        current, _ = _read_current()
        new_doc = merge(current)
        frontmatter_io.write(path, new_doc)
        return WriteOutcome(path=path, version=compute_version(new_doc))

    current, current_version = _read_current()
    attempt = 0
    while current_version == if_version:
        new_doc = merge(current)
        frontmatter_io.write(path, new_doc)
        # Re-verify no writer slipped in between read and atomic rename.
        if compute_version(frontmatter_io.read(path)) == compute_version(new_doc):
            return WriteOutcome(path=path, version=compute_version(new_doc))
        attempt += 1
        if attempt > retries:
            break
        current, current_version = _read_current()

    # Genuine conflict: preserve canonical, park the caller's intent beside it.
    intended = merge(current)
    cpath = conflict_path(path, who=who, when_iso=when_iso)
    frontmatter_io.write(cpath, intended)
    msg = f"version conflict on {path.name}"
    raise VersionConflictError(
        msg,
        retryable=True,
        hint=_STALE_HINT,
        details={
            "conflict_path": str(cpath),
            "expected": if_version,
            "actual": current_version,
            "who": who,
        },
    )


__all__ = [
    "WriteOutcome",
    "canonicalize",
    "check_precondition",
    "compute_version",
    "conflict_path",
    "version_of_file",
    "version_of_text",
    "write_with_precondition",
]
