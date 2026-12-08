"""A weekly spot check of the archive: fetch a random sample of snapshots and prove each one still reads back whole.

A snapshot passes when its bytes hash to the name it is stored under, it decompresses, every file the manifest lists is in
it at the listed size, and (where the session's source file is still exactly the size it was archived at) the bytes equal
that source; a source edited in place is counted as moved, not as a defect (the store hash is the proof).
A store that silently rotted, a truncated upload or a bundler bug shows up here, not on the day the copy is needed.
"""

from __future__ import annotations

import json
import tarfile
from dataclasses import dataclass, field
from typing import IO, TYPE_CHECKING, NotRequired, Protocol, TypedDict

import zstandard
from content_digest import digest_file, digest_stream

from a2kay.packs.agent_sessions.markers import snapshot_key

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from any_objectstore import ObjectStore

    from a2kay.packs.agent_sessions.discover import Session, SessionFile

_PREFIX = "snapshots/"
_SUFFIX = ".tar.zst"


class _ManifestFile(TypedDict):
    """One member a snapshot's ``manifest.json`` lists."""

    name: str
    size: int


class _Manifest(TypedDict):
    """The ``manifest.json`` a snapshot carries first (``bundle.py`` writes it)."""

    session: str
    machine: NotRequired[str]  # absent for this machine's own sessions
    files: list[_ManifestFile]


class _Rng(Protocol):
    def sample(self, population: list[str], k: int) -> list[str]: ...


class ArchiveCorruptError(RuntimeError):
    """A sampled snapshot did not read back whole: the job fails with this, which opens the owner's failure ask."""


@dataclass
class VerifyReport:
    in_store: int = 0  # snapshots the store holds
    sampled: int = 0
    ok: int = 0
    compared_to_source: int = 0  # files whose bytes were also checked against the session's current source file
    source_moved: int = 0  # same-size source files whose bytes changed since archiving: not corruption, the live file moved
    corrupt: list[dict[str, str]] = field(default_factory=list)  # [{"key": ..., "reason": ...}]


def run_verify(store: ObjectStore, *, sample: int, scratch: Path, rng: _Rng, sources: Mapping[str, Session] | None = None) -> VerifyReport:
    """Check ``sample`` snapshots chosen by ``rng``. Reads nothing it does not check, writes only into ``scratch``."""
    keys = [info.key for info in store.list(_PREFIX) if info.key.endswith(_SUFFIX)]
    report = VerifyReport(in_store=len(keys))
    chosen = rng.sample(keys, min(sample, len(keys)))
    scratch.mkdir(parents=True, exist_ok=True)
    for key in chosen:
        report.sampled += 1
        try:
            compared, moved = _check(store, key, scratch, sources or {})
        except Exception as exc:  # noqa: BLE001 - any way a snapshot fails to read back is its verdict, never a crash of the run
            report.corrupt.append({"key": key, "reason": f"{type(exc).__name__}: {exc}"})
        else:
            report.ok += 1
            report.compared_to_source += compared
            report.source_moved += moved
    return report


def corrupt_message(report: VerifyReport) -> str:
    listed = "; ".join(f"{c['key']} ({c['reason']})" for c in report.corrupt[:10])
    more = f"; and {len(report.corrupt) - 10} more" if len(report.corrupt) > 10 else ""
    return f"{len(report.corrupt)} of {report.sampled} sampled archive objects do not read back whole: {listed}{more}"


def _check(store: ObjectStore, key: str, scratch: Path, sources: Mapping[str, Session]) -> tuple[int, int]:
    """Raise on any defect; return how many files matched their source and how many sources had moved on."""
    expected = key.removeprefix(_PREFIX).removesuffix(_SUFFIX)
    assert snapshot_key(expected) == key, key  # noqa: S101 - the listing only yields keys of this shape
    local = scratch / f"{expected}.tar.zst"
    try:
        store.download(key, local)  # refuses bytes that differ from the hash the store recorded
        actual = digest_file(local, length=64)
        if actual != expected:
            msg = f"bytes hash to {actual}, not the name they are stored under"
            raise ValueError(msg)
        return _check_contents(local, sources)
    finally:
        local.unlink(missing_ok=True)


def _check_contents(path: Path, sources: Mapping[str, Session]) -> tuple[int, int]:
    compared = moved = 0
    with path.open("rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as zst, tarfile.open(fileobj=zst, mode="r|") as tar:
        first = tar.next()
        if first is None or first.name != "manifest.json":
            msg = "no manifest.json first"
            raise ValueError(msg)
        manifest: _Manifest = json.loads(_member(tar, first).read())
        files = manifest["files"]
        listed: dict[str, int] = {f["name"]: f["size"] for f in files}
        machine = manifest.get("machine")
        session = sources.get(manifest["session"] if machine is None else f"{machine}/{manifest['session']}")
        local: dict[str, SessionFile] = {f.arcname: f for f in session.files} if session is not None else {}
        seen: set[str] = set()
        for member in tar:
            if member is first:  # iteration replays the members already read
                continue
            stream = _member(tar, member)
            if listed.get(member.name) != member.size:
                msg = f"{member.name}: size {member.size} is not the manifest's {listed.get(member.name)}"
                raise ValueError(msg)
            digest = digest_stream(stream, length=64)
            seen.add(member.name)
            source = local.get(member.name)
            if source is not None and source.size == member.size and source.path.is_file() and source.path.stat().st_size == member.size:
                with source.path.open("rb") as fh:
                    if digest_stream(fh, length=64) != digest:
                        moved += 1  # a live file edited in place (Desktop's metadata): the source moved, the archive did not rot
                        continue
                compared += 1
        missing = sorted(set(listed) - seen)
        if missing:
            msg = f"missing from the archive: {', '.join(missing[:5])}"
            raise ValueError(msg)
    return compared, moved


def _member(tar: tarfile.TarFile, member: tarfile.TarInfo) -> IO[bytes]:
    stream = tar.extractfile(member)
    if stream is None:
        msg = f"{member.name}: not a regular file"
        raise ValueError(msg)
    return stream
