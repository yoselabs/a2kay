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
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from yaml_merge import merge_into

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

FENCE = "---"
_YAML = YAML(typ="rt")
_YAML.preserve_quotes = True
_YAML.indent(mapping=2, sequence=4, offset=2)


@dataclass
class Document:
    # Frontmatter is arbitrary user YAML — the dict[str, Any] looseness is the
    # contract (the no-dict-str-any lint is disabled for this reason).
    frontmatter: dict[str, Any]
    body: str

    def with_frontmatter(self, frontmatter: Mapping[str, Any], *, body: str | None = None) -> Document:
        """This document with its frontmatter replaced, keeping its comments.

        ``frontmatter`` is the COMPLETE new mapping, never a patch: a key it omits
        is removed. ``self.frontmatter`` donates the comments and nothing else, so
        the right argument is the ``{**doc.frontmatter, "k": v}`` payload a caller
        already builds, and ``{"k": v}`` would truncate the document.

        Every write path goes through this instead of constructing ``Document``
        from the payload directly. A plain dict does not carry ruamel's comment
        attachments, so spreading the parsed map into one dropped the leading
        document comment and every per-key trailing comment — the loss ``parse``
        returns a ``CommentedMap`` un-copied to avoid, defeated one step later.
        """
        merged = cast("dict[str, Any]", merge_into(self.frontmatter, frontmatter))
        return Document(frontmatter=merged, body=self.body if body is None else body)


class FrontmatterError(ValueError):
    """Raised when frontmatter is malformed.

    Three causes, and the third is the common one: an unclosed fence, a document
    that is not a YAML mapping, and YAML the parser cannot read at all. That last
    case used to escape as ruamel's own ``YAMLError`` — which meant the four call
    sites built to survive one bad file (the gate, the vault walk, feedback,
    provenance) all caught ``FrontmatterError`` and none of them caught the
    failure that actually happens, so a single broken file took down a whole-vault
    operation. The parser's message and position are preserved, and the original
    is kept as ``__cause__``.
    """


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
    body = body.removeprefix("\n")

    try:
        loaded: Any = _YAML.load(fm_text) if fm_text.strip() else None
    except YAMLError as exc:
        # `exc` carries the mark (line/column) and the parser's explanation; keep
        # both, since a report naming only "malformed" cannot be acted on.
        msg = f"malformed frontmatter YAML: {exc}"
        raise FrontmatterError(msg) from exc
    # Absent, blank, or an explicit `null` document all mean "no frontmatter".
    parsed: Any = loaded if loaded is not None else {}
    if not isinstance(parsed, dict):
        msg = "frontmatter must be a YAML mapping"
        raise FrontmatterError(msg)
    # Return ruamel's CommentedMap as-is, NOT dict(parsed): it is a dict
    # subclass, so every caller keeps working, and it is the only thing that
    # carries the user's comments and key order through to `dump`. Copying it
    # into a plain dict silently deleted every comment a human wrote in their
    # own frontmatter on the next write.
    return Document(frontmatter=parsed, body=body)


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
    """Atomically write ``doc`` to ``path`` (via :func:`a2kay.core.atomic_io.atomic_write_text`)."""
    atomic_write_text(path, dump(doc))
