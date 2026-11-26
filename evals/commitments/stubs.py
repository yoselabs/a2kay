"""Stub filers: no model, no vault. A filer takes the gold's calls and returns predicted task dicts (see `score.py`).

`oracle` replays the gold, so it must score 1.0 (it proves the harness). `wrong` is deliberately wrong in every field, so
it must score low (it proves the scorer can tell). The real job plugs in as another filer of the same shape.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from evals.commitments.gold import Gold, GoldTask
from evals.commitments.job import job_filer

Filer = Callable[[Gold], list[dict[str, Any]]]

_NEXT_FIRMNESS = {"unaccepted": "hedged", "hedged": "firm", "firm": "unaccepted"}
_PROJECTS = ("project/acme-portal", "project/fabrikam-migration", "project/internal-ops")


def _row(task: GoldTask) -> dict[str, Any]:
    return {
        "assignee": task.assignee,
        "owed_to": list(task.owed_to),
        "firmness": task.firmness,
        "due": task.due,
        "due_approximate": task.due_approximate,
        "project": task.project,
        "derived_from": list(task.calls),
        "excerpts": list(task.excerpts),
    }


def oracle(gold: Gold) -> list[dict[str, Any]]:
    return [_row(t) for t in gold.tasks]


def _month_later(day: str | None) -> str:
    when = date.fromisoformat(day) if day else date(2026, 1, 1)
    return date(when.year + (when.month == 12), when.month % 12 + 1, 1).isoformat()


def wrong(gold: Gold) -> list[dict[str, Any]]:
    """Right passages, wrong everything else, and every task filed twice with no sources."""
    out: list[dict[str, Any]] = []
    for task in gold.tasks:
        row = _row(task)
        row["assignee"] = "person/nobody-in-particular"
        row["owed_to"] = ["person/somebody-else"]
        row["firmness"] = _NEXT_FIRMNESS[task.firmness]
        row["due"] = _month_later(task.due)
        row["due_approximate"] = not task.due_approximate
        current = task.project if task.project in _PROJECTS else _PROJECTS[-1]
        row["project"] = _PROJECTS[(_PROJECTS.index(current) + 1) % len(_PROJECTS)] if task.project else _PROJECTS[0]
        row["derived_from"] = list[str]()
        out += [row, dict(row)]
    return out


#: `job`: the real read-the-call job (a2kay-ptj9.16) over a temp vault, its model faked to answer from the gold (what a
#: perfect reader says), so the score is the job's own rules. `job-blank`: the same job, a model that hears nothing.
STUBS: dict[str, Filer] = {"oracle": oracle, "wrong": wrong, "job": job_filer("oracle"), "job-blank": job_filer("blank")}
