from __future__ import annotations

from collections.abc import Callable
from datetime import date

from evals.commitments.gold import Gold, GoldTask
from evals.commitments.job import job_filer
from evals.commitments.score import FiledTask

Filer = Callable[[Gold], list[FiledTask]]

_NEXT_FIRMNESS = {"unaccepted": "hedged", "hedged": "firm", "firm": "unaccepted"}
_PROJECTS = ("project/acme-portal", "project/fabrikam-migration", "project/internal-ops")


def _row(task: GoldTask) -> FiledTask:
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


def oracle(gold: Gold) -> list[FiledTask]:
    return [_row(t) for t in gold.tasks]


def _month_later(day: str | None) -> str:
    when = date.fromisoformat(day) if day else date(2026, 1, 1)
    return date(when.year + (when.month == 12), when.month % 12 + 1, 1).isoformat()


def wrong(gold: Gold) -> list[FiledTask]:
    out: list[FiledTask] = []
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
        out += [row, row.copy()]
    return out


STUBS: dict[str, Filer] = {"oracle": oracle, "wrong": wrong, "job": job_filer("oracle"), "job-blank": job_filer("blank")}
