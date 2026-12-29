from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, Self

from git_porcelain.porcelain import git_env

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


class Blobs:
    def __init__(self, vault: Path, ambient: Mapping[str, str]) -> None:
        self.process = subprocess.Popen(
            ["git", "-C", str(vault), "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=git_env(ambient),
        )
        self.cache: dict[str, bytes | None] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        if self.process.stdin is not None:
            self.process.stdin.close()
        if self.process.stdout is not None:
            self.process.stdout.close()
        if exc and exc[0] is not None:
            self.process.terminate()
        code = self.process.wait()
        if code and (not exc or exc[0] is None):
            msg = f"git cat-file failed: {code}"
            raise ValueError(msg)

    def read(self, oid: str) -> bytes | None:
        if oid in self.cache:
            return self.cache[oid]
        if "\n" in oid or "\r" in oid:
            msg = "batch reads require object ids"
            raise ValueError(msg)
        source, destination = self.process.stdout, self.process.stdin
        if source is None or destination is None:
            msg = "git cat-file pipes unavailable"
            raise ValueError(msg)
        destination.write(oid.encode("ascii") + b"\n")
        destination.flush()
        header = source.readline().split()
        if header == [oid.encode("ascii"), b"missing"]:
            self.cache[oid] = None
            return None
        if len(header) != len(("oid", "type", "size")) or header[1] != b"blob" or not header[2].isdigit():
            msg = f"invalid git cat-file response: {header!r}"
            raise ValueError(msg)
        size = int(header[2])
        data = source.read(size)
        if len(data) != size or source.read(1) != b"\n":
            msg = "incomplete git cat-file content"
            raise ValueError(msg)
        self.cache[oid] = data
        return data
