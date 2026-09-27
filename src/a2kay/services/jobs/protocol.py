"""The job subprocess protocol — what the runner and the job process agree on.

Three strings, spelled once. The runner (a service) spawns ``python -m a2kay.jobsdk``
(an entrypoint) and reads its result; the in-serve spawner routes the job back over the
spoke through two environment variables. Before this module, the runner imported the
entrypoint for the marker and the spawner and the entrypoint each spelled the env names.
"""

from __future__ import annotations

#: Prefix of the one stdout line carrying the job's JSON result.
RESULT_MARKER = "__A2KAY_JOB_RESULT__"

#: Set by the in-serve spawner; their presence makes the job's ctx loop back over the
#: spoke instead of opening the vault in-process.
SPOKE_URL_ENV = "A2KAY_SPOKE_URL"
SPOKE_TOKEN_ENV = "A2KAY_SPOKE_TOKEN"  # noqa: S105 — the env var's NAME, not a secret

__all__ = ["RESULT_MARKER", "SPOKE_TOKEN_ENV", "SPOKE_URL_ENV"]
