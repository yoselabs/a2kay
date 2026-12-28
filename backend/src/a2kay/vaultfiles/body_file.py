from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.files import frontmatter_io
from a2kay.core.secret_names import refuse_secret_name
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.attachments import looks_binary
from a2kay.vaultfiles.attachments import allowed_ingest_path

if TYPE_CHECKING:
    from pathlib import Path

ARGUMENT = "body_file.local_file"

BODY_FILE_LIMIT = 2 * 1024 * 1024

_ATTACH_INSTEAD = 'attach it with attach={"local_file": …} and write what it is as the body'


def read_body_file(local_file: str, vault: Path, *, strip_front_matter: bool = False) -> str:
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
    if looks_binary(data):
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


__all__ = ["BODY_FILE_LIMIT", "read_body_file"]
