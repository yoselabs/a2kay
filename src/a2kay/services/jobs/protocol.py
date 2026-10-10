"""The job subprocess protocol — what the in-serve spawner and the job process agree on.

Two environment variable names, spelled once: the spawner routes the job back over the
spoke through them. The result line's marker and the arguments on stdin belong to
:mod:`any_proc.run`, which owns both ends.
"""

from __future__ import annotations

#: Set by the in-serve spawner; their presence makes the job's ctx loop back over the
#: spoke instead of opening the vault in-process.
SPOKE_URL_ENV = "A2KAY_SPOKE_URL"
SPOKE_TOKEN_ENV = "A2KAY_SPOKE_TOKEN"  # noqa: S105 — the env var's NAME, not a secret

__all__ = ["SPOKE_TOKEN_ENV", "SPOKE_URL_ENV"]
