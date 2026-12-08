"""One session snapshot: a deterministic ``tar.zst`` whose file name is the sha256 of its own bytes.

Deterministic means the same files build the same bytes: entries in name order, no owner, no timestamps, one compression
thread. So a session that did not change builds the same object, and a store that already holds it takes nothing new.
"""

from __future__ import annotations

import io
import json
import tarfile
from dataclasses import dataclass
from typing import IO, TYPE_CHECKING

import zstandard
from content_digest import digest_file

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.packs.agent_sessions.discover import Session, SessionFile

_LEVEL = 10
_FORMAT = 1


@dataclass(frozen=True)
class Snapshot:
    path: Path
    sha256: str
    size: int


class _Bounded:
    """At most ``size`` bytes of a file: a transcript that is still being written reads as it stood when it was found."""

    def __init__(self, stream: IO[bytes], size: int) -> None:
        self._stream, self._left = stream, size

    def read(self, n: int = -1) -> bytes:
        n = self._left if n < 0 else min(n, self._left)
        data = self._stream.read(n)
        self._left -= len(data)
        return data


def build_snapshot(session: Session, out_dir: Path) -> Snapshot:
    """Write the session's snapshot into ``out_dir`` as ``<sha256>.tar.zst``.

    Raises:
        OSError: a file vanished or shrank since the session was found.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f".{session.id}.partial"
    files = sorted(session.files, key=lambda f: f.arcname)
    body = {"format": _FORMAT, "session": session.id, "slug": session.slug, "files": [{"name": f.arcname, "size": f.size} for f in files]}
    if session.machine is not None:  # absent for this machine, so its hashes stay what they were
        body["machine"] = session.machine
    manifest = json.dumps(body, sort_keys=True).encode()
    try:
        compressor = zstandard.ZstdCompressor(level=_LEVEL, threads=0)
        with (
            tmp.open("wb") as raw,
            compressor.stream_writer(raw, closefd=False) as zst,
            tarfile.open(fileobj=zst, mode="w|", format=tarfile.PAX_FORMAT) as tar,
        ):
            tar.addfile(_info("manifest.json", len(manifest)), io.BytesIO(manifest))
            for f in files:
                _add(tar, f)
        sha = digest_file(tmp, length=64)
        final = out_dir / f"{sha}.tar.zst"
        tmp.replace(final)
    finally:
        tmp.unlink(missing_ok=True)
    return Snapshot(final, sha, final.stat().st_size)


def _add(tar: tarfile.TarFile, f: SessionFile) -> None:
    with f.path.open("rb") as stream:
        tar.addfile(_info(f.arcname, f.size), _Bounded(stream, f.size))


def _info(name: str, size: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = size, 0, 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info
