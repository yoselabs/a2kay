from __future__ import annotations

from pathlib import PurePosixPath

from any_file import SECRET_NAME_PATTERNS, secret_pattern

from a2kay.core.typed_errors import SecretFileNameError


def refuse_secret_name(path: str, *, argument: str) -> None:
    pattern = secret_pattern(path)
    if pattern is None:
        return
    name = PurePosixPath(path).name
    msg = (
        f"secret_file_name: {name!r} is named like a secret file ({pattern}), and secret files never enter the "
        "knowledge base or its history; rename it, or leave the secret out"
    )
    raise SecretFileNameError(msg, hint="rename the file and retry", details={"name": name, "pattern": pattern, "argument": argument})


__all__ = ["SECRET_NAME_PATTERNS", "refuse_secret_name", "secret_pattern"]
