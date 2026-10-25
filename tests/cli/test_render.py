"""The doctor's exit code (ADR 0072): which findings never fail it."""

from __future__ import annotations

import re
from pathlib import Path

from a2kay.cli.render import WORK_DOWN, exit_for

_ADR = next((Path(__file__).parents[2] / "docs" / "adr").glob("0072-*.md"))
_DOCTOR = ("graph", "doctor")


def _decided_work_down() -> set[str]:
    """The codes ADR 0072's table decides as work-down, normalize or removed."""
    codes: set[str] = set()
    for raw in _ADR.read_text().splitlines():
        line = raw.strip()
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("|") and len(cells) == 4 and re.search(r"work-down|normalize|removed", cells[2]):
            codes |= set(re.findall(r"[a-z_]+", cells[0].replace("**", "")))
    return codes


def test_the_codes_that_never_fail_the_doctor_are_ones_the_adr_decides_as_work_down() -> None:
    assert _decided_work_down() >= WORK_DOWN


def _report(check: str, severity: str) -> dict[str, object]:
    return {"schema_findings": [{"check": check, "severity": severity}]}


def test_a_work_down_warn_exits_0_and_any_other_warn_or_block_exits_1() -> None:
    assert exit_for(_DOCTOR, _report("duplicate_body", "warn")) == 0
    assert exit_for(_DOCTOR, _report("shadowed_name", "info")) == 0
    assert exit_for(_DOCTOR, _report("thread_missing", "warn")) == 0
    assert exit_for(_DOCTOR, _report("unplaced_file", "warn")) == 1
    assert exit_for(_DOCTOR, _report("near_duplicate", "warn")) == 1
    assert exit_for(_DOCTOR, _report("duplicate_alias", "block")) == 1
    assert exit_for(_DOCTOR, {"broken_refs": [{"link_text": "x"}]}) == 1
