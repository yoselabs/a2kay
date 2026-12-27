"""Every attachment manifest in the vault against the bytes on disk (attachments-behind-a-blob-store D8).

Reads only. The manifest is the record, and git keeps it; the bytes are what an unfetched
LFS object, a lost file or a hand edit can make wrong. ``missing`` and ``mismatch`` are the
two a restore or a clone must clear, and an LFS pointer standing in for the bytes is a
``mismatch`` because its hash is not theirs.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.core.entity import AttachmentEntry
from a2kay.core.sliced import run_sliced
from a2kay.core.typed_errors import NotFoundError
from a2kay.core.uri import parse as parse_uri
from a2kay.core.vault import attachments as att
from a2kay.vaultfiles.walk import iter_indexable, iter_stored
from a2kay.wire.models import AttachmentProblem

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from pathlib import Path

    from a2kay.core.entity import Meta
    from a2kay.core.schema import EntityType
    from a2kay.services.entity.store import EntityStore

_CHUNK = 1024 * 1024


@dataclass
class Findings:
    """What one walk found; ``unhashed`` holds each entity's entries with the hash filled in."""

    ok: int = 0
    problems: list[AttachmentProblem] = field(default_factory=list)
    lfs_bytes: int = 0
    unhashed: dict[str, list[dict[str, object]]] = field(default_factory=dict)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _head(path: Path) -> bytes:
    with path.open("rb") as handle:
        return handle.read(8192)


def _holds_attachments(vault: Path, rel: str) -> bool:
    """Whether the file at ``rel`` can have an attachment to check: it names ``attachments`` or has a folder.

    Read off the raw text, so the walk parses only the few entities that hold any. ``attachments`` is
    the manifest's one key; a file that does not spell it holds no entry.
    """
    if att.attachments_dir(vault / rel).is_dir():
        return True
    try:
        return "attachments" in (vault / rel).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return True  # unreadable here: leave it to the parse, which says so


def check(vault: Path, schemas: Mapping[str, EntityType], paths: Collection[str] | None = None) -> Findings:
    """Walk every entity with attachments (or only those at ``paths``) and compare each entry with its file."""
    found = Findings()
    holders = [p.relative_to(vault).as_posix() for p in iter_indexable(vault, paths)]
    for stored in iter_stored(vault, schemas, [rel for rel in holders if _holds_attachments(vault, rel)]):
        uri = str(stored.entity.ref)
        meta = stored.entity.meta
        entries: list[dict[str, object]] = [e.stored() for e in meta.attachments] if meta is not None else []
        folder = att.attachments_dir(vault / stored.rel)
        if not entries and not folder.is_dir():
            continue
        filled: list[dict[str, object]] = []
        backfill = False
        for entry in entries:
            verdict, checked = _verdict(folder, entry, found)
            filled.append(checked)
            backfill = backfill or verdict == "unhashed"
            if verdict is None:
                found.ok += 1
            else:
                name = str(entry.get("name") or "")
                rel = (folder / name).relative_to(vault).as_posix()
                found.problems.append(AttachmentProblem(entity=uri, name=name, path=rel, verdict=verdict))
        if backfill:
            found.unhashed[uri] = [_ordered(e) for e in filled]
        # A projection file is recorded by the entry of the attachment it mirrors (ADR 0054).
        recorded = {str(e.get("name") or "") for e in entries} | _projection_files(meta)
        if folder.is_dir():
            for stray in sorted(p for p in folder.iterdir() if p.is_file() and p.name not in recorded):
                rel = stray.relative_to(vault).as_posix()
                found.problems.append(AttachmentProblem(entity=uri, name=stray.name, path=rel, verdict="unrecorded"))
    return found


async def backfill_hashes(store: EntityStore, vault: Path, schemas: Mapping[str, EntityType], uris: Collection[str]) -> int:
    """Record the hash of every unhashed entry of ``uris``' entities, a slice of the write lock at a time.

    ``uris`` come from an earlier :func:`check`, and an agent can have written since, so each entity
    is checked again under the lock and records what that finds: an entity gone, or no longer
    unhashed, is passed over, and one whose manifest changed is backfilled from the new manifest,
    never overwritten with the old. Returns how many entries were filled in.
    """
    filled = 0

    def record(uri: str) -> None:
        nonlocal filled
        ref = parse_uri(uri)
        try:
            rel = store.locate(ref)
        except NotFoundError:
            return
        now = check(vault, schemas, [rel])
        entries = now.unhashed.get(uri)
        if entries is None:
            return
        store.record_attachments(ref, [AttachmentEntry.model_validate(e) for e in entries])
        filled += sum(1 for p in now.problems if p.entity == uri and p.verdict == "unhashed")

    await run_sliced(list(uris), record, hold=store.write)
    return filled


def _projection_files(meta: Meta | None) -> set[str]:
    """The projection files the entity's manifest names."""
    entries: list[AttachmentEntry] = meta.attachments if meta is not None else []
    return {e.projection.file for e in entries if e.projection is not None and e.projection.file}


def _verdict(folder: Path, entry: dict[str, object], found: Findings) -> tuple[str | None, dict[str, object]]:
    """One entry's verdict (None = ok) and the entry, its hash filled in when it had none."""
    name = str(entry.get("name") or "")
    path = folder / name
    if not name or not path.is_file():
        return "missing", entry
    if not att.is_text_name(name):
        found.lfs_bytes += path.stat().st_size
    actual = _sha256(path)
    if entry.get("sha256") is None:
        return "unhashed", {**entry, "sha256": actual}
    if entry["sha256"] != actual:
        return "mismatch", entry
    if att.is_text_name(name) and att.looks_binary(_head(path)):
        return "binary_as_text", entry
    return None, entry


_KEY_ORDER = ("name", "media_type", "size", "sha256", "role")


def _ordered(entry: dict[str, object]) -> dict[str, object]:
    """The entry in the manifest's key order, with any other key kept after."""
    return {**{k: entry[k] for k in _KEY_ORDER if k in entry}, **{k: v for k, v in entry.items() if k not in _KEY_ORDER}}


__all__ = ["Findings", "backfill_hashes", "check"]
