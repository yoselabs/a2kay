"""Atomic read/write of `.md` files with YAML frontmatter.

Uses ``ruamel.yaml`` to preserve key order and comments on round-trip, and
``os.replace`` for crash safety: write into a sibling tempfile, then atomic
rename. A partial write never leaves a half-formed `.md` on disk.

Layout: a fenced YAML block delimited by ``---`` lines at the top of the file;
everything after the closing fence is the body. Files without a fence have
an empty frontmatter dict.
"""

from __future__ import annotations

import io
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

FENCE = "---"
_YAML = YAML(typ="rt")
_YAML.preserve_quotes = True
_YAML.indent(mapping=2, sequence=4, offset=2)


@dataclass
class Document:
    # Frontmatter is arbitrary user YAML — the dict[str, Any] looseness is the
    # contract (a2kit's A2K-NO-DICT-STR-ANY is disabled for this reason).
    frontmatter: dict[str, Any]
    body: str


class FrontmatterError(ValueError):
    """Raised when frontmatter is malformed (unclosed fence, non-mapping)."""


def read(path: Path) -> Document:
    """Parse ``path`` into frontmatter + body. Missing fence ⇒ empty fm."""
    text = path.read_text(encoding="utf-8")
    return parse(text)


def parse(text: str) -> Document:
    """Pure parser for testability — no filesystem dependency."""
    if not text.startswith(FENCE):
        return Document(frontmatter={}, body=text)

    lines = text.splitlines(keepends=True)
    # First line is the opening fence; find the closing fence.
    closing = None
    for i in range(1, len(lines)):
        if lines[i].rstrip("\n\r") == FENCE:
            closing = i
            break
    if closing is None:
        msg = "unclosed frontmatter fence"
        raise FrontmatterError(msg)

    fm_text = "".join(lines[1:closing])
    body = "".join(lines[closing + 1 :])
    # Drop one leading newline after the closing fence (cosmetic convention).
    if body.startswith("\n"):
        body = body[1:]

    parsed = _YAML.load(fm_text) if fm_text.strip() else {}
    if parsed is None:
        parsed = {}
    if not isinstance(parsed, dict):
        msg = "frontmatter must be a YAML mapping"
        raise FrontmatterError(msg)
    return Document(frontmatter=dict(parsed), body=body)


def dump(doc: Document) -> str:
    """Serialize ``doc`` to the on-disk string form."""
    if not doc.frontmatter:
        return doc.body
    buf = io.StringIO()
    _YAML.dump(doc.frontmatter, buf)
    fm = buf.getvalue()
    if not fm.endswith("\n"):
        fm += "\n"
    return f"{FENCE}\n{fm}{FENCE}\n{doc.body}"


def write(path: Path, doc: Document) -> None:
    """Atomically write ``doc`` to ``path`` (tempfile + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(dump(doc))
            fh.flush()
            os.fsync(fh.fileno())
        Path(tmp_name).replace(path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
