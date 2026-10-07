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

This module is pure (no router/IO state) so the same token is computed
identically by the read path, the write precondition, and any test.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from a2kay.core import frontmatter_io
from a2kay.core.document import Document
from a2kay.core.typed_errors import VersionConflictError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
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


def version_of(mapping: Mapping[str, Any], body: str) -> str:
    """SHA-256 hex digest of a mapping plus a body, canonicalized — no document needed.

    What a storage that keeps no file (the memory store) versions its entities by.
    """
    canonical = _canonical_frontmatter(dict(mapping)) + "\n" + _canonical_body(body)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_version(doc: Document) -> str:
    """SHA-256 hex digest of ``doc``'s canonical form."""
    return version_of(doc.frontmatter, doc.body)


def version_of_text(text: str) -> str:
    """Convenience: parse on-disk text then compute its version."""
    return compute_version(frontmatter_io.parse(text))


def version_of_file(path: Path) -> str:
    """Compute the current version of the file at ``path``."""
    return compute_version(frontmatter_io.read(path))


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


@dataclass(frozen=True)
class WriteOutcome:
    """Result of a precondition-guarded write."""

    path: Path
    version: str  # new canonical version after the write


def check_precondition(path: Path, if_version: str | None, *, force: bool = False) -> None:
    """Raise unless the file at ``path`` is still at ``if_version`` (ADR 0020).

    The read-only half of the precondition, for the verbs that change a file's
    existence or location rather than its content — ``delete`` and ``move``. They
    have no intended document to merge, so :func:`write_with_precondition` does not
    fit; what they share with it is the *answer*, and that is what this makes one
    thing: the same ``version_conflict`` code, the same ``policy`` kind and the same
    ``retryable`` flag a self-correcting client reads. Both verbs used to hand-roll the
    check and raise an ``input`` error, so a client matching on the error got a
    different answer depending on which verb it had called.

    No retry: there is nothing to re-merge against a fresher base. ``details`` carries
    ``expected``/``actual``; the store that called this adds the entity as it is now.
    """
    if force or if_version is None:
        return
    current = version_of_file(path)
    if current == if_version:
        return
    msg = f"version conflict on {path.name}"
    raise VersionConflictError(msg, details={"expected": if_version, "actual": current})


def write_with_precondition(
    path: Path,
    *,
    merge: Callable[[Document], Document],
    if_version: str | None = None,
    force: bool = False,
    retries: int = 2,
) -> WriteOutcome:
    """Write with an optional version precondition (ADR 0020).

    ``merge`` receives the current on-disk :class:`Document` (or an empty one if
    the file does not exist) and returns the :class:`Document` to write — so a
    retry re-reads and re-merges against the freshest base.

    - ``force`` or no ``if_version`` → merge + write unconditionally (last-write-wins).
    - precondition matches → merge + write, return the new version. A writer that
      slips in between the read and the rename is retried up to ``retries`` times.
    - precondition stale → :class:`VersionConflictError`; the file is untouched.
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

    msg = f"version conflict on {path.name}"
    raise VersionConflictError(msg, details={"expected": if_version, "actual": current_version})


__all__ = [
    "PARTIAL",
    "WriteOutcome",
    "canonicalize",
    "check_precondition",
    "compute_version",
    "partial",
    "split_partial",
    "unseal",
    "version_of_file",
    "version_of_text",
    "write_with_precondition",
]
