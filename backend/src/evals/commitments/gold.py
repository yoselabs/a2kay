"""The gold set: fictional calls and the tasks a careful reader files from them.

Layout of a gold directory: `calls/*.yml` (one call each: id, date, speakers map, transcript) and `tasks.yml` (a list of
tasks, each with the calls it was said in and the promise passage verbatim from each call).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from ruamel.yaml import YAML

if TYPE_CHECKING:
    from pathlib import Path

_YAML = YAML(typ="safe")

FIRMNESS = ("unaccepted", "hedged", "firm")


def norm(text: str) -> str:
    """Case and whitespace folded: how excerpts are compared."""
    return re.sub(r"\s+", " ", text).strip().lower()


def project_of(value: object) -> str | None:
    """The project, with root counted as unknown: None, "" and "root" are all None."""
    return None if value in (None, "", "root") else str(value)


@dataclass(frozen=True)
class Call:
    id: str
    date: date
    speakers: dict[str, str | None]  # label as said -> resolved ref; None is an unmatched speaker
    projects: list[str]  # the roster's confirmed projects for this call
    transcript: str


@dataclass(frozen=True)
class GoldTask:
    id: str
    assignee: str | None
    owed_to: tuple[str, ...]
    firmness: str
    due: str | None
    due_approximate: bool
    project: str | None
    calls: tuple[str, ...]
    excerpts: tuple[str, ...]
    due_words: dict[str, str]  # call id -> the words that gave the date there


@dataclass(frozen=True)
class Gold:
    calls: dict[str, Call]
    tasks: list[GoldTask]


def _as_iso(value: object) -> str | None:
    return None if value is None else str(value)


def load_gold(root: Path) -> Gold:
    """Read a gold directory; a task whose excerpt is not in its call's transcript is refused."""
    calls: dict[str, Call] = {}
    for path in sorted((root / "calls").glob("*.yml")):
        raw = _YAML.load(path.read_text())
        call = Call(
            id=raw["id"],
            date=raw["date"] if isinstance(raw["date"], date) else date.fromisoformat(raw["date"]),
            speakers=dict(raw["speakers"]),
            projects=list(raw.get("projects") or []),
            transcript=raw["transcript"],
        )
        calls[call.id] = call
    tasks: list[GoldTask] = []
    for raw in _YAML.load((root / "tasks.yml").read_text()):
        task = GoldTask(
            id=raw["id"],
            assignee=raw.get("assignee"),
            owed_to=tuple(raw.get("owed_to") or ()),
            firmness=raw["firmness"],
            due=_as_iso(raw.get("due")),
            due_approximate=bool(raw.get("due_approximate")),
            project=project_of(raw.get("project")),
            calls=tuple(raw["calls"]),
            excerpts=tuple(raw["excerpts"]),
            due_words=dict(raw.get("due_words") or {}),
        )
        _check(task, calls)
        tasks.append(task)
    return Gold(calls=calls, tasks=tasks)


def _check(task: GoldTask, calls: dict[str, Call]) -> None:
    if task.firmness not in FIRMNESS:
        msg = f"{task.id}: firmness {task.firmness!r} is not one of {FIRMNESS}"
        raise ValueError(msg)
    if task.due_approximate and not task.due:
        msg = f"{task.id}: due_approximate without due"
        raise ValueError(msg)
    for call_id in task.calls:
        if call_id not in calls:
            msg = f"{task.id}: unknown call {call_id}"
            raise ValueError(msg)
    texts = [norm(calls[c].transcript) for c in task.calls]
    for excerpt in task.excerpts:
        if not any(norm(excerpt) in text for text in texts):
            msg = f"{task.id}: excerpt not in any of its calls: {excerpt!r}"
            raise ValueError(msg)
    for call_id in task.calls:
        if not any(norm(e) in norm(calls[call_id].transcript) for e in task.excerpts):
            msg = f"{task.id}: no excerpt from call {call_id}"
            raise ValueError(msg)
