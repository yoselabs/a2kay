"""The job subprocess protocol — what the in-serve spawner and the job process agree on.

Three environment variable names, spelled once: the spawner routes the job back over the
spoke through two of them, and a run by hand may bound its model calls with the third. The
result line's marker and the arguments on stdin belong to :mod:`any_proc.run`, which owns both ends.
"""

from __future__ import annotations

#: Set by the in-serve spawner; their presence makes the job's ctx loop back over the
#: spoke instead of opening the vault in-process.
SPOKE_URL_ENV = "A2KAY_SPOKE_URL"
SPOKE_TOKEN_ENV = "A2KAY_SPOKE_TOKEN"  # noqa: S105 — the env var's NAME, not a secret

#: Set by ``admin run_job --max-model-calls N`` for that one child: the run may make up to N model calls whatever
#: the day's ceiling, each still charged to the day. A scheduled or event run never inherits it (``runner._child_env``).
MAX_MODEL_CALLS_ENV = "A2KAY_MAX_MODEL_CALLS"

__all__ = ["MAX_MODEL_CALLS_ENV", "SPOKE_TOKEN_ENV", "SPOKE_URL_ENV"]
