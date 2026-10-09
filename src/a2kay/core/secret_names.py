"""File names that hold a secret by convention, and so never enter a vault (secret-names).

One list for every file, note or attachment alike, matched case-insensitively against the
basename in any folder. Each pattern names a file that holds a credential because of what
it is, never one whose name merely mentions a secret: ``token.png`` and ``secret-plan.md``
are knowledge, and refusing them left their writes silently out of history (a2kay-npdx).

A verb refuses a matching name before it writes anything (:func:`refuse_secret_name`);
history's refuse-list is the same predicate, as a backstop for files that arrive by hand.
"""

from __future__ import annotations

import fnmatch
from pathlib import PurePosixPath

from a2kay.core.typed_errors import SecretFileNameError

#: Basename patterns, lowercase. Why each is here is in the vault-history spec.
SECRET_NAME_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    ".envrc",
    "*.pem",
    "*.key",
    "credentials",
    "credentials.json",
    "client_secret*.json",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ecdsa_sk",
    "id_ed25519",
    "id_ed25519_sk",
)


def secret_pattern(path: str) -> str | None:
    """The pattern ``path``'s file name matches, or None when it is not a secret file."""
    name = PurePosixPath(path).name.lower()
    return next((pattern for pattern in SECRET_NAME_PATTERNS if fnmatch.fnmatchcase(name, pattern)), None)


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
