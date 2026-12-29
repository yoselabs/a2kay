from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.record_merge import Record
from a2kay.services.history.side_metadata import RecordCommit, changed_fields, derive_side
from a2kay.vaultfiles import documents

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.record_merge import Side


def read_sides(
    vault: Path,
    base: str,
    commits_oldest_first: Sequence[git.Commit],
    *,
    record_paths: Collection[str],
    ambient: Mapping[str, str],
) -> dict[str, Side]:
    return sides(base, commits_oldest_first, record_paths, lambda path, revision: git.show_at(vault, path, revision, ambient=ambient))


def sides(
    base: str,
    commits_oldest_first: Sequence[git.Commit],
    record_paths: Collection[str],
    read: Callable[[str, str], str | None],
) -> dict[str, Side]:
    histories: dict[str, list[RecordCommit]] = {}
    for commit in commits_oldest_first:
        for path in dict.fromkeys(commit.paths):
            if path in record_paths:
                record = _read_record(path, commit.sha, read)
                parent = _read_record(path, f"{commit.sha}^", read)
                histories.setdefault(path, []).append(
                    RecordCommit(commit.at, commit.trailers, record, frozenset(changed_fields(parent, record)))
                )
    return {
        path: replace(
            derive_side(path, _read_record(path, base, read), history),
            record=_read_record(path, commits_oldest_first[-1].sha, read),
        )
        for path, history in histories.items()
    }


def _read_record(
    path: str,
    rev: str,
    read: Callable[[str, str], str | None],
) -> Record | None:
    text = read(path, rev)
    if text is None:
        return None
    document = documents.parse(text)
    return Record(dict(document.frontmatter), document.body)
