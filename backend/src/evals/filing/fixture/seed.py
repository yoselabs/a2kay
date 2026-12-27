"""Replay a plan through the real CLI, so every file on disk is one the write path accepted."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from evals.filing.fixture.data import Plan


class Ran(Protocol):
    """What `seed_vault` reads of one CLI run: `subprocess.CompletedProcess[str]` or a test's stand-in."""

    @property
    def returncode(self) -> int: ...
    @property
    def stdout(self) -> str: ...
    @property
    def stderr(self) -> str: ...


def refusals(stdout: str) -> list[str]:
    """The items a batch answer refused: a result with a `code` and no `ref` (the CLI exits 0 on them)."""
    try:
        results = json.loads(stdout)["results"]
    except (ValueError, KeyError, TypeError):
        return [f"unreadable answer: {stdout[:300]}"]
    return [f"{r.get('code')}: {r.get('message')}" for r in results if "ref" not in r]


def seed_vault(kay: Sequence[str], plan: Plan, *, run: Callable[..., Ran] = subprocess.run) -> int:
    """Create every item through the CLI `kay` (an argv prefix, bound to the vault); return how many were sent.

    Raises RuntimeError naming the batch and the output when the CLI answers non-zero or a batch item is refused.
    """
    sent = 0
    for n, batch in enumerate(plan, 1):
        result = run(
            [*kay, "entity", "create", "--no-candidates", "--items", json.dumps(batch, ensure_ascii=False)],
            capture_output=True,
            text=True,
            check=False,
        )
        refused = refusals(result.stdout) if result.returncode == 0 else [result.stdout + result.stderr]
        if refused:
            msg = f"seeding batch {n}/{len(plan)} failed (rc={result.returncode}): {'; '.join(refused)[-1500:]}"
            raise RuntimeError(msg)
        sent += len(batch)
    return sent
