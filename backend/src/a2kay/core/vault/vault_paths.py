from __future__ import annotations

from pathlib import PurePath, PurePosixPath

DERIVED_SUFFIX = ".distilled.md"

ARCHIVE_DIR = "Archive"


def _parts(rel: str | PurePath) -> tuple[str, ...]:
    return PurePosixPath(str(rel).replace("\\", "/")).parts


def is_derived(rel: str | PurePath) -> bool:
    parts = _parts(rel)
    return bool(parts) and parts[-1].endswith(DERIVED_SUFFIX)


def is_config(rel: str | PurePath) -> bool:
    return any(part.startswith(".") for part in _parts(rel)[:-1])


def is_archived(rel: str | PurePath) -> bool:
    parts = _parts(rel)
    return bool(parts) and parts[0] == ARCHIVE_DIR


def is_attachment(rel: str | PurePath) -> bool:
    return any(part == "attachments" or part.endswith(".attachments") for part in _parts(rel)[:-1])


def is_indexable(rel: str | PurePath) -> bool:
    name = _parts(rel)[-1] if _parts(rel) else ""
    return name.endswith(".md") and not (is_derived(rel) or is_config(rel) or is_archived(rel) or is_attachment(rel))


def derived_sibling(rel: str | PurePath) -> str:
    path = PurePosixPath(str(rel).replace("\\", "/"))
    return str(path.with_name(path.stem + DERIVED_SUFFIX))


__all__ = [
    "ARCHIVE_DIR",
    "DERIVED_SUFFIX",
    "derived_sibling",
    "is_archived",
    "is_attachment",
    "is_config",
    "is_derived",
    "is_indexable",
]
