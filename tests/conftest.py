"""Shared pytest fixtures."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture
def short_sock_dir() -> Iterator[Path]:
    """A short ``/tmp`` dir for AF_UNIX socket nodes.

    The macOS ``sun_path`` cap (104 bytes) makes pytest's deep ``tmp_path``
    unusable for a socket path; the vault/config can still live under
    ``tmp_path`` — only the socket node needs the short home.
    """
    d = Path(tempfile.mkdtemp(prefix="a2k", dir="/tmp"))
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)
