"""Score filed tasks against the gold: recall and precision per field.

The output contract is the task fields of the task kind plus `derived_from` and `excerpts`; one prediction is a dict:
`assignee` (ref or None), `owed_to` (list of refs), `firmness`, `due` (ISO day or None), `due_approximate` (bool),
`project` (ref, or None/"root"/"" for the root), `derived_from` (list of call ids), `excerpts` (list of passages).

Matching: a predicted task belongs to the gold task one of whose excerpts it overlaps (either contains the other,
case and spacing folded); the first predicted task matches first, the rest of the same gold task are duplicates.
Per field a row counts only values that are *set*: recall over gold tasks that have a value, precision over predicted tasks
that have one. A spurious task's values are wrong values. `dedupe` is the exact `derived_from` set on exactly one task.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, TypedDict

from evals.commitments.gold import norm, project_of

if TYPE_CHECKING:
    from collections.abc import Callable

    from evals.commitments.gold import Gold, GoldTask


class FiledTask(TypedDict, total=False):
    """One predicted task, the fields the output contract above names."""

    assignee: str | None
    owed_to: list[str]
    firmness: str | None
    due: str | None
    due_approximate: bool
    project: str | None
    derived_from: list[str]
    excerpts: list[str]


FIELDS = ("assignee", "owed_to", "firmness", "due", "due_approximate", "project", "dedupe")


@dataclass(frozen=True)
class Row:
    field: str
    recall: float | None  # None: nothing in the gold to find
    precision: float | None  # None: nothing predicted to judge
    found: int
    gold: int
    right: int
    predicted: int


def _overlap(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    return bool(a) and bool(b) and (a in b or b in a)


def _match(gold: Gold, predicted: list[FiledTask]) -> dict[int, GoldTask | None]:
    """Predicted index -> its gold task, None when spurious."""
    out: dict[int, GoldTask | None] = {}
    for i, task in enumerate(predicted):
        out[i] = next((g for g in gold.tasks if any(_overlap(p, e) for p in task.get("excerpts") or [] for e in g.excerpts)), None)
    return out


def _due_ok(gold_task: GoldTask, value: str | None) -> bool:
    if value is None or gold_task.due is None:
        return False
    return value[:7] == gold_task.due[:7] if gold_task.due_approximate else value == gold_task.due


# per field: (gold value is set, predicted value is set, predicted value is right for this gold task)
_Spec = tuple[
    "Callable[[GoldTask], bool]",
    "Callable[[FiledTask], bool]",
    "Callable[[GoldTask, FiledTask], bool]",
]
_SPECS: dict[str, _Spec] = {
    "assignee": (lambda g: g.assignee is not None, lambda p: bool(p.get("assignee")), lambda g, p: p.get("assignee") == g.assignee),
    "owed_to": (lambda g: bool(g.owed_to), lambda p: bool(p.get("owed_to")), lambda g, p: set(p.get("owed_to") or []) == set(g.owed_to)),
    "firmness": (lambda _g: True, lambda p: bool(p.get("firmness")), lambda g, p: p.get("firmness") == g.firmness),
    "due": (lambda g: g.due is not None, lambda p: bool(p.get("due")), lambda g, p: _due_ok(g, p.get("due"))),
    "due_approximate": (
        lambda g: g.due_approximate,
        lambda p: bool(p.get("due_approximate")),
        lambda g, p: g.due_approximate and bool(p.get("due_approximate")),
    ),
    "project": (
        lambda g: g.project is not None,
        lambda p: project_of(p.get("project")) is not None,
        lambda g, p: project_of(p.get("project")) == g.project,
    ),
}


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def score(gold: Gold, predicted: list[FiledTask]) -> list[Row]:
    """One row per field, `task` first: did the job find the commitments at all."""
    match = _match(gold, predicted)
    by_gold: dict[str, list[int]] = {}
    for i, g in match.items():
        if g is not None:
            by_gold.setdefault(g.id, []).append(i)
    rows = [_task_row(gold, predicted, by_gold)]
    for name, (g_set, p_set, p_right) in _SPECS.items():
        g_with = [g for g in gold.tasks if g_set(g)]
        found = sum(1 for g in g_with if any(p_right(g, predicted[i]) for i in by_gold.get(g.id, [])[:1]))
        p_with = [i for i, p in enumerate(predicted) if p_set(p)]
        right = sum(1 for i in p_with if (g := match[i]) is not None and by_gold[g.id][0] == i and p_right(g, predicted[i]))
        rows.append(Row(name, _ratio(found, len(g_with)), _ratio(right, len(p_with)), found, len(g_with), right, len(p_with)))
    rows.append(_dedupe_row(gold, predicted, match, by_gold))
    return rows


def _task_row(gold: Gold, predicted: list[FiledTask], by_gold: dict[str, list[int]]) -> Row:
    found = sum(1 for g in gold.tasks if g.id in by_gold)
    right = sum(len(v) for v in by_gold.values())
    return Row("task", _ratio(found, len(gold.tasks)), _ratio(right, len(predicted)), found, len(gold.tasks), right, len(predicted))


def _dedupe_row(gold: Gold, predicted: list[FiledTask], match: dict[int, GoldTask | None], by_gold: dict[str, list[int]]) -> Row:
    def exact(g: GoldTask, p: FiledTask) -> bool:
        return set(p.get("derived_from") or []) == set(g.calls)

    found = sum(1 for g in gold.tasks if len(by_gold.get(g.id, [])) == 1 and exact(g, predicted[by_gold[g.id][0]]))
    right = sum(1 for i, g in match.items() if g is not None and len(by_gold[g.id]) == 1 and exact(g, predicted[i]))
    return Row("dedupe", _ratio(found, len(gold.tasks)), _ratio(right, len(predicted)), found, len(gold.tasks), right, len(predicted))
