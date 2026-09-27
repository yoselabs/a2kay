"""The job SDK — what a job file imports, and the process it runs in (ADR 0018).

A job author writes ``run(ctx)`` and types ``ctx`` as :class:`JobCtx`::

    from a2kay.jobsdk import JobCtx

The runner spawns ``python -m a2kay.jobsdk <job.py>``. This package is an entrypoint: it
sits above the composition root, and nothing in a2kay's own layers imports it.
"""

from __future__ import annotations

from a2kay.jobsdk.ctx import GraphFacadeLike, JobContext, JobCtx, LoopbackCtx

__all__ = ["GraphFacadeLike", "JobContext", "JobCtx", "LoopbackCtx"]
