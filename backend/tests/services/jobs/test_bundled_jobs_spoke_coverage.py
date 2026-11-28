"""Every verb a bundled job calls on its ctx has a scenario that runs it over the spoke (ADR 0080).

Bundled jobs run as loopback children: each ctx call crosses the spoke and comes back rehydrated. A fake
ctx in a unit test never crosses it, so `match-evidence` read `hit.ref` on a search hit and got a dict
(2026-11-10) with every unit test green. The scenarios are in
`tests/usecases/jobs/a_job_reads_and_writes_through_the_spoke.feature`; they name a verb as `ctx.<verb>(`.
"""

from __future__ import annotations

import ast
from pathlib import Path

from a2kay.services.jobs.manifest import bundled_jobs_dir

SPOKE_FEATURE = Path(__file__).resolve().parents[2] / "usecases" / "jobs" / "a_job_reads_and_writes_through_the_spoke.feature"
#: Local to the job's own process: no spoke is crossed.
LOCAL = {"llm"}


def _chain(node: ast.expr) -> list[str]:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return [node.id, *reversed(parts)] if isinstance(node, ast.Name) else []


def ctx_verbs(source: str) -> set[str]:
    """`ctx.read` and `ctx.graph.query` for each call on a name `ctx` in `source`."""
    verbs: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            chain = _chain(node.func)
            if len(chain) >= 2 and chain[0] == "ctx" and chain[1] not in LOCAL:
                verbs.add(".".join(chain[1:]))
    return verbs


def test_the_scan_reads_plain_nested_and_aliased_free_calls() -> None:
    found = ctx_verbs("def run(ctx):\n    ctx.read(ref='a')\n    ctx.graph.query(type_='b')\n    ctx.llm.complete('c')\n    other.read()\n")
    assert found == {"read", "graph.query"}


def test_every_ctx_verb_a_bundled_job_calls_has_a_spoke_scenario() -> None:
    called = {v for path in bundled_jobs_dir().glob("*.py") if not path.name.startswith("_") for v in ctx_verbs(path.read_text("utf-8"))}
    assert called, "the scan found no ctx call in any bundled job"
    scenarios = SPOKE_FEATURE.read_text("utf-8")
    missing = sorted(v for v in called if f"ctx.{v}(" not in scenarios)
    assert not missing, f"no spoke scenario runs: {', '.join(f'ctx.{v}' for v in missing)}"
