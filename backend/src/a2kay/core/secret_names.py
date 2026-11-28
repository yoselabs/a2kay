"""File names that hold a secret by convention, and so never enter a vault (secret-names).

One list for every file, note or attachment alike, matched case-insensitively against the
basename in any folder. Each pattern names a file that holds a credential because of what
it is, never one whose name merely mentions a secret: ``token.png`` and ``secret-plan.md``
are knowledge, and refusing them left their writes silently out of history (a2kay-npdx).

The patterns and the match are the shelf's (``any_file.secret_pattern``); the refusal is
a2kay's. A verb refuses a matching name before it writes anything (:func:`refuse_secret_name`);
history's refuse-list is the same predicate, as a backstop for files that arrive by hand.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from any_file import SECRET_NAME_PATTERNS, secret_pattern

from a2kay.core.typed_errors import SecretFileNameError


def refuse_secret_name(path: str, *, argument: str) -> None:
    """Raise ``secret_file_name`` when ``path``'s file name is a secret file's.

    ``argument`` names what the caller passed that produced the name (``attach.name``, ``id``).
    """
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
