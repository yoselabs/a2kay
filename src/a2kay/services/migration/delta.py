"""Sort every in-scope source file by whether the vault holds it (k-delta-migration D1).

Coverage comes from ``k_source`` alone. A ``k_source`` naming a file means that file was
migrated; one naming a folder means the folder was read whole at the baseline — the
source corpus's commit the July pass read. Against that baseline a file is ``covered``
(present and unchanged), ``edited`` (changed) or ``added`` (absent). A file under no linked
folder is ``unlinked``: nothing in the vault came from it.

Known gap (design D1): the July Projects pass was shallow, so some ``covered`` project
files were never migrated. And a file written in the days before the baseline commit may
be in it unseen. Reports say ``covered``, not ``migrated``, for that reason.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from lean_wire import is_empty

from a2kay.services.files.walk import iter_entities

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.migration.source_scope import SourceScope

State = Literal["excluded", "migrated", "covered", "edited", "added", "unlinked"]


@dataclass
class DeltaReport:
    states: dict[str, State] = field(default_factory=dict)

    def counts(self) -> dict[str, Counter[str]]:
        """State counts per top folder."""
        out: dict[str, Counter[str]] = {}
        for rel, state in self.states.items():
            out.setdefault(rel.split("/", 1)[0], Counter())[state] += 1
        return out

    def having(self, state: State) -> list[str]:
        return sorted(rel for rel, s in self.states.items() if s == state)


def linked_sources(vault: Path, schemas: Mapping[str, EntityType]) -> dict[str, str | None]:
    """Every ``k_source`` in the vault, with the ``source_hash`` stamped beside it if any.

    A source several entities carry (a fan-out) keeps the first hash found; they were all
    written from the same bytes.
    """
    out: dict[str, str | None] = {}
    for entity in iter_entities(vault, schemas):
        extra = entity.fields.get("extra")
        if not isinstance(extra, Mapping):
            continue
        source = extra.get("k_source")
        if is_empty(source) or not str(source).strip("/ "):
            continue
        digest = extra.get("source_hash")
        if out.get(str(source)) is None:
            out[str(source)] = str(digest) if not is_empty(digest) else None
    return out


def baseline_tree(root: Path, rev: str) -> dict[str, str]:
    """Path -> git blob id of every file in the source repo at ``rev``. Reads git, not files."""
    listing = subprocess.run(["git", "-C", str(root), "ls-tree", "-r", rev], check=True, capture_output=True, text=True).stdout
    tree: dict[str, str] = {}
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        tree[path] = meta.split()[2]
    return tree


def blob_id(data: bytes) -> str:
    """The id git gives these bytes, so a file compares with the baseline tree unread by git."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def _linked_folder(rel: str, linked: Mapping[str, str | None]) -> bool:
    parts = rel.split("/")
    return any("/".join(parts[:i]) in linked for i in range(1, len(parts)))


def classify(scope: SourceScope, tops: Iterable[str], *, linked: Mapping[str, str | None], baseline: Mapping[str, str]) -> DeltaReport:
    """One state per file under ``tops``. An excluded file is named, never opened."""
    report = DeltaReport()
    for rel, excluded in scope.walk(tops):
        report.states[rel] = "excluded" if excluded else _state(scope, rel, linked, baseline)
    return report


def _state(scope: SourceScope, rel: str, linked: Mapping[str, str | None], baseline: Mapping[str, str]) -> State:
    if rel in linked:
        stamped = linked[rel]
        data = (scope.root / rel).read_bytes()
        if stamped is not None:
            return "migrated" if hashlib.sha256(data).hexdigest() == stamped else "edited"
        return "edited" if rel in baseline and baseline[rel] != blob_id(data) else "migrated"
    if not _linked_folder(rel, linked):
        return "unlinked"
    if rel not in baseline:
        return "added"
    return "covered" if baseline[rel] == blob_id((scope.root / rel).read_bytes()) else "edited"


__all__ = ["DeltaReport", "State", "baseline_tree", "blob_id", "classify", "linked_sources"]
