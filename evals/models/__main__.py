"""`python -m evals.models` — run the real-model checks and write their report.

`just eval models` runs this. It runs pytest in this process over `checks.py`, with
`A2KAY_FAKE_MODELS` unset so every check loads the real weights, and records each check's
outcome and time. The baseline is that every check passes: the run ends with the checks that
did not, and exits non-zero when there are any.
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

import pytest

from a2kay.services.search import embed

_CHECKS = Path(__file__).with_name("checks.py")


@dataclass(frozen=True)
class Check:
    """One check's result: its name, `passed`/`failed`/`skipped`, and its time over every phase."""

    id: str
    outcome: str
    seconds: float


class _Recorder:
    """A pytest plugin that keeps each check's outcome and time (setup, call and teardown summed)."""

    def __init__(self) -> None:
        self._seen: dict[str, tuple[str, float]] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        outcome, seconds = self._seen.get(report.nodeid, ("passed", 0.0))
        if outcome == "passed" and report.outcome != "passed":
            outcome = report.outcome
        self._seen[report.nodeid] = (outcome, seconds + report.duration)

    def checks(self) -> list[Check]:
        return [Check(nodeid.rpartition("::")[2], outcome, seconds) for nodeid, (outcome, seconds) in self._seen.items()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.models", description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path(".eval/models"), help="where report.json and report.md go")
    parser.add_argument("-k", dest="only", default=None, help="only the checks this pytest -k expression selects")
    args = parser.parse_args(argv)
    os.environ.pop(embed.FAKE_MODELS_ENV, None)
    recorder = _Recorder()
    pytest_args = ["-q", "-p", "no:cacheprovider", str(_CHECKS)]
    if args.only:
        pytest_args += ["-k", args.only]
    pytest.main(pytest_args, plugins=[recorder])
    checks = recorder.checks()
    json_path, md_path = write_report(checks, args.out_dir)
    for c in checks:
        print(f"  {c.outcome:<7} {c.seconds:7.1f} s  {c.id}")
    print(against_baseline(checks))
    print(f"report: {md_path}  {json_path}")
    return 0 if checks and all(c.outcome == "passed" for c in checks) else 1


def against_baseline(checks: list[Check]) -> str:
    """The delta from the baseline, which is every check passing."""
    if not checks:
        return "vs baseline (every check passes): no check ran"
    missed = [c.id for c in checks if c.outcome != "passed"]
    if not missed:
        return f"vs baseline (every check passes): all {len(checks)} pass"
    return f"vs baseline (every check passes): {len(missed)} of {len(checks)} did not: {', '.join(missed)}"


def write_report(checks: list[Check], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, md_path = out_dir / "report.json", out_dir / "report.md"
    passed = sum(c.outcome == "passed" for c in checks)
    total = sum(c.seconds for c in checks)
    data = {"passed": passed, "total": len(checks), "seconds": round(total, 2), "checks": [asdict(c) for c in checks]}
    json_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    rows = "".join(f"| {c.id} | {c.outcome} | {c.seconds:.1f} |\n" for c in checks)
    md = f"# models eval\n\n{passed} of {len(checks)} checks pass, {total:.1f} s.\n\n| check | outcome | seconds |\n|---|---|---|\n{rows}"
    md_path.write_text(md, encoding="utf-8")
    return json_path, md_path


if __name__ == "__main__":
    raise SystemExit(main())
