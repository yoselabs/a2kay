from __future__ import annotations

import os
from hashlib import sha256
from typing import TYPE_CHECKING, Protocol

import git_porcelain as git
from atomic_io import atomic_write_text
from pydantic import BaseModel, ConfigDict

from a2kay.services.history.sync import snapshots
from a2kay.vaultfiles.walk import iter_indexable

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.history.commits import History


class Notice(BaseModel):
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")

    path: str
    reason: str
    side: str
    content: bytes | None
    git_content: bytes | None = None
    mode: str | None = None
    field: str | None = None
    value_present: bool = True
    job_run: str | None = None
    source_path: str | None = None


class Pending(BaseModel):
    merge: str
    notices: list[Notice]


class AskWriter(Protocol):
    async def create(self, *, type_: str, title: str, fields: dict[str, object], body: str) -> object: ...


def _directory(vault: Path) -> Path:
    directory = git.git_dir(vault)
    if directory is None:
        msg = "cannot preserve dropped values outside a git repository"
        raise ValueError(msg)
    return directory / "record-merge-asks"


def preserve(vault: Path, sha: str, notices: list[Notice]) -> None:
    if not notices:
        return
    directory = _directory(vault)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    held = [_with_binary_content(vault, notice) for notice in notices]
    atomic_write_text(directory / f"{sha}.json", Pending(merge=sha, notices=held).model_dump_json())


def _with_binary_content(vault: Path, notice: Notice) -> Notice:
    pointer = notice.content
    if pointer is None or not pointer.startswith(b"version https://git-lfs.github.com/spec/"):
        return notice
    data = (vault / (notice.source_path or notice.path)).read_bytes()
    oid = next(
        (line.removeprefix(b"oid sha256:").decode("ascii") for line in pointer.splitlines() if line.startswith(b"oid sha256:")), None
    )
    if notice.side != "late" or oid is None or sha256(data).hexdigest() != oid:
        msg = f"cannot preserve the dropped LFS content for {notice.path}; materialize it locally before syncing"
        raise ValueError(msg)
    return notice.model_copy(update={"content": data, "git_content": pointer})


def _token(data: bytes | None) -> str | None:
    held = snapshots.record(data)
    if held is None or held.fields.get("asked_by") != "sync-merge":
        return None
    payload = held.fields.get("payload")
    value = payload.get("merge_notice") if isinstance(payload, dict) else None
    return value if isinstance(value, str) else None


def _matches(data: bytes | None, token: str, notice: Notice) -> bool:
    held = snapshots.record(data)
    return held is not None and held.fields.get("payload") == {"merge_notice": token, **notice.model_dump(mode="json")}


async def file_pending(vault: Path, entities: AskWriter, history: History) -> None:
    for journal in sorted(_directory(vault).glob("*.json")):
        pending = Pending.model_validate_json(journal.read_text(encoding="utf-8"))
        if not git.is_ancestor(vault, pending.merge, "HEAD", ambient=os.environ):
            continue
        for index, notice in enumerate(pending.notices):
            token = f"{pending.merge}:{index}"
            committed = snapshots.snapshot(vault, "HEAD", os.environ)
            if any(_matches(data, token, notice) for path, data in committed.items() if path.endswith(".md")):
                continue
            held_paths = {str(path.relative_to(vault)) for path in iter_indexable(vault) if _token(path.read_bytes()) == token}
            if not held_paths:
                _ = await entities.create(
                    type_="ask",
                    title=f"Sync kept another value for {notice.path}",
                    fields={
                        "asked_by": "sync-merge",
                        "options": ["acknowledged"],
                        "payload": {"merge_notice": token, **notice.model_dump(mode="json")},
                    },
                    body=(
                        f"{notice.reason}. The complete other version is saved with this question. "
                        "A missing version means the file was deleted.\n"
                    ),
                )
                held_paths = {str(path.relative_to(vault)) for path in iter_indexable(vault) if _token(path.read_bytes()) == token}
            if not held_paths:
                msg = f"sync ask was not written; dropped value remains in {journal}"
                raise ValueError(msg)
            _ = history.record_dirty(
                "sync: preserve dropped value", principal="sync", select=lambda entry, selected=held_paths: entry.path in selected
            )
            committed = snapshots.snapshot(vault, "HEAD", os.environ)
            if not any(_matches(committed.get(path), token, notice) for path in held_paths):
                msg = f"sync ask was not committed; dropped value remains in {journal}"
                raise ValueError(msg)
        journal.unlink()
