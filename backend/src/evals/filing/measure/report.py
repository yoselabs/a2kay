"""One run measured: `RunReport`, and `measure_run`, which counts what the run left."""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from evals.filing.measure.logs import (
    FILED_KINDS,
    PROVENANCE_KINDS,
    Call,
    classify_error,
    classify_find,
    load_calls,
    normalize_verb,
    recoveries,
)
from evals.filing.measure.units import UnitResult, pair_units
from evals.filing.measure.vault import Entity, has_provenance, norm, parent_project, read_entities, refs_of

if TYPE_CHECKING:
    from pathlib import Path

    from evals.filing import AnswerKey, TaskKey


@dataclass
class RunReport:
    name: str
    task: str
    cohort: str
    index: str
    calls: int = 0
    verbs: Counter[str] = field(default_factory=Counter)
    find_use: Counter[str] = field(default_factory=Counter)
    usage_errors: Counter[str] = field(default_factory=Counter)
    refusals: Counter[str] = field(default_factory=Counter)
    crashes: int = 0
    failed: int = 0
    recovered: int = 0
    first_create_call: int | None = None
    first_find_hit: bool | None = None
    new_by_kind: Counter[str] = field(default_factory=Counter)
    parent: Counter[str] = field(default_factory=Counter)
    provenance: dict[str, tuple[int, int]] = field(default_factory=dict)  # kind -> (covered, total)
    with_excerpts: int = 0
    minutes_written: bool | None = None
    speakers_right: bool | None = None
    duplicates: list[str] = field(default_factory=list)
    deleted_in_history: int = 0
    units: list[UnitResult] = field(default_factory=list)


def _first_create(calls: list[Call]) -> int | None:
    return next((i + 1 for i, c in enumerate(calls) if normalize_verb(c.args) == "create"), None)


def _first_find_hit(calls: list[Call], parent: str) -> bool | None:
    """Did the first find by words show the right parent? None when the run never searched by words."""
    for call in calls:
        if normalize_verb(call.args) == "find" and classify_find(call.args) == "text":
            return parent in call.output or parent.split("/", 1)[-1] in call.output
    return None


def _calls_section(report: RunReport, calls: list[Call], parent: str) -> None:
    report.calls = len(calls)
    for call in calls:
        verb = normalize_verb(call.args)
        report.verbs[verb] += 1
        if verb == "find":
            report.find_use[classify_find(call.args)] += 1
        err = classify_error(call)
        if err is None:
            continue
        if err[0] == "usage":
            report.usage_errors[err[1]] += 1
        elif err[0] == "crash":
            report.crashes += 1
        else:
            report.refusals[err[1]] += 1
    report.failed, report.recovered = recoveries(calls)
    report.first_create_call = _first_create(calls)
    report.first_find_hit = _first_find_hit(calls, parent)


def _duplicates(new: list[Entity], before: dict[str, Entity], seeded: str | None) -> list[str]:
    known = {(e.type, norm(e.title)) for e in before.values()}
    for e in before.values():
        known |= {(e.type, norm(str(a))) for a in e.listed("aliases")}
    out: list[str] = []
    seen: set[tuple[str, str]] = set()
    for e in new:
        key = (e.type, norm(e.title))
        if e.type == "conversation" and seeded:
            out.append(f"second conversation {e.ref}")
        elif key in known or key in seen:
            out.append(f"{e.ref} repeats a title")
        seen.add(key)
    return out


def _deleted_in_history(vault: Path, base_head: str | None) -> int:
    if not base_head:
        return 0
    done = subprocess.run(
        ["git", "-C", str(vault), "log", "--diff-filter=D", "--name-only", "--pretty=format:", f"{base_head}..HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return len([line for line in done.stdout.splitlines() if line.strip().endswith(".md")])


def measure_run(run_dir: Path, key: AnswerKey) -> RunReport:
    """Everything one run left, counted. `run_dir/run.json` says what the run was; the key says what was right."""
    info = json.loads((run_dir / "run.json").read_text())
    task = key["tasks"][info["task"]]
    report = RunReport(run_dir.name, info["task"], info["cohort"], info["index"])
    logs = [(run_dir / n).read_text(errors="replace") if (run_dir / n).exists() else "" for n in ("out.log", "calls.log")]
    calls = load_calls(*logs)
    _calls_section(report, calls, key["parent"])

    vault = run_dir / "vault"
    baseline: dict[str, str] = json.loads((run_dir / "baseline.json").read_text())
    after = read_entities(vault)
    before = _baseline_entities(run_dir)
    new = [after[p] for p in after if p not in baseline]
    seeded = task.get("conversation")
    filed = [e for e in new if e.type in FILED_KINDS]
    report.new_by_kind = Counter(e.type for e in new)
    report.parent = Counter(_parent_class(e, key) for e in filed)
    for kind in PROVENANCE_KINDS:
        of_kind = [e for e in new if e.type == kind]
        report.provenance[kind] = (sum(has_provenance(e) for e in of_kind), len(of_kind))
    report.with_excerpts = sum(bool(e.fm.get("excerpts")) for e in filed)
    report.duplicates = _duplicates(new, before, seeded)
    report.deleted_in_history = _deleted_in_history(vault, info.get("base_head"))
    if seeded:
        _minutes_section(report, after, seeded, task)
    report.units = pair_units(task["units"], filed)
    return report


def _baseline_entities(run_dir: Path) -> dict[str, Entity]:
    snap = run_dir / "baseline-entities.json"
    if not snap.exists():
        return {}
    return {
        p: Entity(p, v["type"], v["id"], v["title"], {"aliases": v.get("aliases", [])}, "") for p, v in json.loads(snap.read_text()).items()
    }


def _parent_class(entity: Entity, key: AnswerKey) -> str:
    proj = parent_project(entity)
    if proj == key["parent"]:
        return "target"
    if proj in key["decoys"]:
        return "decoy"
    return "other" if proj else "none"


def _minutes_section(report: RunReport, after: dict[str, Entity], seeded: str, task: TaskKey) -> None:
    conv = next((e for e in after.values() if e.ref == seeded), None)
    if conv is None:
        report.minutes_written = False
        return
    report.minutes_written = conv.fm.get("minutes") != "pending" and bool(conv.body.strip())
    wanted = task.get("speakers", {})
    if wanted:
        got = {str(s.get("label")): refs_of(s.get("person")) for s in conv.listed("speakers") if isinstance(s, dict)}
        report.speakers_right = all(f"person/{person}" in got.get(label, []) for label, person in wanted.items())


# --- groups and the table -------------------------------------------------------------------------------------------
