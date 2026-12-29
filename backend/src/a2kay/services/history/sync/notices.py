from __future__ import annotations

import asyncio
import os
from hashlib import sha256
from typing import TYPE_CHECKING, Protocol

import git_porcelain as git
from atomic_io import atomic_write_text
from pydantic import BaseModel, ConfigDict

from a2kay.core.vault.vault_paths import is_indexable
from a2kay.services.git_blobs import Blobs
from a2kay.services.history.sync import snapshots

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


async def file_pending(vault: Path, entities: AskWriter, history: History) -> None:
    journals = sorted(_directory(vault).glob("*.json"))
    if not journals:
        return
    with Blobs(vault, os.environ) as blobs:
        for journal in journals:
            await _file_journal(vault, journal, entities, history, blobs)


async def _file_journal(vault: Path, journal: Path, entities: AskWriter, history: History, blobs: Blobs) -> None:
    pending = Pending.model_validate_json(await asyncio.to_thread(journal.read_text, encoding="utf-8"))
    if not git.is_ancestor(vault, pending.merge, "HEAD", ambient=os.environ):
        return
    committed = _committed_payloads(vault, _notice_paths(vault, pending.merge, committed=True), blobs)
    for index, notice in enumerate(pending.notices):
        token = f"{pending.merge}:{index}"
        payload = {"merge_notice": token, **notice.model_dump(mode="json")}
        if payload in committed:
            continue
        held_paths = _held_paths(vault, token)
        if not held_paths:
            _ = await entities.create(
                type_="ask",
                title=f"Sync kept another value for {notice.path}",
                fields={"asked_by": "sync-merge", "options": ["acknowledged"], "payload": payload},
                body=(
                    f"{notice.reason}. The complete other version is saved with this question. "
                    "A missing version means the file was deleted.\n"
                ),
            )
            held_paths = _held_paths(vault, token)
        if not held_paths:
            msg = f"sync ask was not written; dropped value remains in {journal}"
            raise ValueError(msg)
        _ = history.record_dirty(
            "sync: preserve dropped value", principal="sync", select=lambda entry, selected=held_paths: entry.path in selected
        )
        if payload not in _committed_payloads(vault, held_paths, blobs):
            msg = f"sync ask was not committed; dropped value remains in {journal}"
            raise ValueError(msg)
        committed.append(payload)
    await asyncio.to_thread(journal.unlink)


def _notice_paths(vault: Path, token: str, *, committed: bool = False) -> set[str]:
    reader = git.RealRepo(vault, ambient=os.environ)
    scope = ("HEAD",) if committed else ("--untracked", "--no-exclude-standard")
    result = reader.try_run(vault, "grep", "-I", "-l", "-z", "-F", "-e", token, *scope, "--", "*.md")
    if result.rc not in {0, 1}:
        msg = f"cannot inspect sync asks: {result.err}"
        raise ValueError(msg)
    paths = {path for path in result.raw.decode("utf-8", "surrogateescape").split("\0") if path}
    return {path.partition(":")[2] for path in paths} if committed else {path for path in paths if is_indexable(path)}


def _held_paths(vault: Path, token: str) -> set[str]:
    return {path for path in _notice_paths(vault, token) if _token((vault / path).read_bytes()) == token}


def _committed_payloads(vault: Path, paths: set[str], blobs: Blobs) -> list[dict[str, object]]:
    tree = git.RealRepo(vault, ambient=os.environ).tree("HEAD")
    if tree is None:
        msg = "cannot read committed sync asks"
        raise ValueError(msg)
    payloads: list[dict[str, object]] = []
    for path in paths & tree.files.keys():
        mode, oid = tree.files[path]
        held = snapshots.record(blobs.read(oid)) if mode in {"100644", "100755"} else None
        payload = held.fields.get("payload") if held is not None else None
        if isinstance(payload, dict):
            payloads.append(payload)
    return payloads
