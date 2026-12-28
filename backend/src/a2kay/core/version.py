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


SHORT = 8


def _blind(frontmatter: Mapping[str, object]) -> Mapping[str, object]:
    held = frontmatter.get("attachments")
    if not isinstance(held, list):
        return frontmatter
    kept = [
        {k: v for k, v in cast("dict[object, object]", e).items() if k != "projection"} if isinstance(e, dict) else e
        for e in cast("list[object]", held)
    ]
    return {**frontmatter, "attachments": kept}


def _full(doc: Document) -> str:
    return any_frontmatter.compute_version(doc)


def compute_version(doc: Document) -> str:
    return version_of(doc.frontmatter, doc.body)


def version_of(frontmatter: Mapping[str, object], body: str) -> str:
    return any_frontmatter.version_of(_blind(frontmatter), body)[:SHORT]


def version_of_file(path: Path) -> str:
    return compute_version(any_frontmatter.read(path))


def version_of_text(text: str) -> str:
    return compute_version(frontmatter_io.parse(text))


def _expected(path: Path, given: str) -> str:
    if len(given) == SHORT:
        try:
            doc = any_frontmatter.read(path)
        except FileNotFoundError:
            return f"!{given}"
        if compute_version(doc) == given:
            return _full(doc)
    return f"!{given}"


PARTIAL = "~part"


def partial(version: str) -> str:
    if version.endswith(PARTIAL):
        return version
    return hashlib.sha256(f"part:{version}".encode()).hexdigest()[:SHORT] + PARTIAL


def unseal(given: str, current: str) -> str:
    return current if given.endswith(PARTIAL) and partial(current) == given else given


def split_partial(version: str) -> tuple[str, bool]:
    if version.endswith(PARTIAL):
        return version[: -len(PARTIAL)], True
    return version, False


def _conflict(exc: StaleVersionError, path: Path) -> VersionConflictError:
    expected = exc.expected.removeprefix("!")
    try:
        actual = version_of_file(path) if exc.actual is not None else None
    except FileNotFoundError:
        actual = None
    return VersionConflictError(str(exc), details={"expected": expected, "actual": actual})


def check_precondition(path: Path, if_version: str | None, *, force: bool = False) -> None:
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
