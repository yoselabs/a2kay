"""A body read from a local file: the text a write stores as an entity's body (ADR 0058).

An agent that already holds a long text on disk names the file instead of retyping it through
the call (a2kay-6x01.1: retyped transcripts were ~70% of an import session's tokens). The file
is read under the same guard as an attachment's: only from the vault and the attach folders,
never a secret file's name, never past a size cap, and only on a same-host server, which is
the MCP layer's to gate by leaving the argument out of the schema.

Unlike an attachment, the bytes become Markdown in the entity's file, so they must be UTF-8
text: a binary file is refused with the attach to use instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.files import frontmatter_io
from a2kay.core.secret_names import refuse_secret_name
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.attachments import looks_binary
from a2kay.vaultfiles.attachments import allowed_ingest_path

if TYPE_CHECKING:
    from pathlib import Path

#: What the wire calls the path (the refusals name it).
ARGUMENT = "body_file.local_file"

#: The largest file a body is read from. A body is Markdown in the entity's own file, read and
#: indexed whole; a text past this is an attachment, whose projection is read by lines.
BODY_FILE_LIMIT = 2 * 1024 * 1024

_ATTACH_INSTEAD = 'attach it with attach={"local_file": …} and write what it is as the body'


def read_body_file(local_file: str, vault: Path, *, strip_front_matter: bool = False) -> str:
    """The text of ``local_file`` as a body: its front matter left out when ``strip_front_matter``.

    Refused ``invalid_argument`` (``details.argument`` the wire's ``body_file.local_file``) for a
    path outside the vault and the attach folders, a directory or device, a file over
    :data:`BODY_FILE_LIMIT`, bytes that are not UTF-8 text, and front matter that does not parse;
    ``secret_file_name`` for a secret file's name. Every check before the read but the last two.
    """
    path = allowed_ingest_path(local_file, vault, argument=ARGUMENT)
    refuse_secret_name(str(path), argument=ARGUMENT)
    if not path.is_file():
        msg = f"invalid_argument: {local_file} is not a file"
        raise InvalidArgumentError(msg, details={"argument": ARGUMENT, "value": local_file})
    size = path.stat().st_size
    if size > BODY_FILE_LIMIT:
        msg = f"invalid_argument: {local_file} is {size} bytes, over the {BODY_FILE_LIMIT} a body is read from"
        details: dict[str, object] = {"argument": ARGUMENT, "reason": "too_large", "limit": BODY_FILE_LIMIT}
        raise InvalidArgumentError(msg, hint=_ATTACH_INSTEAD, details=details)
    text = _text(path.read_bytes())
    if text is None:
        msg = f"invalid_argument: {local_file} is not UTF-8 text, so it cannot be a body"
        raise InvalidArgumentError(msg, hint=_ATTACH_INSTEAD, details={"argument": ARGUMENT, "reason": "not_text"})
    if not strip_front_matter:
        return text
    try:
        return frontmatter_io.parse(text).body
    except frontmatter_io.FrontmatterError as exc:
        msg = f"invalid_argument: the front matter of {local_file} does not parse ({exc})"
        hint = "send it without strip_front_matter to keep the file whole"
        raise InvalidArgumentError(msg, hint=hint, details={"argument": ARGUMENT, "reason": "front_matter"}) from exc


def _text(data: bytes) -> str | None:
    """``data`` decoded, or ``None`` for bytes that are not UTF-8 text (a NUL byte marks a binary)."""
    if looks_binary(data):
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


__all__ = ["BODY_FILE_LIMIT", "read_body_file"]
