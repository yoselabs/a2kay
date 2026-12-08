"""Runs grouped and set out as tables."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from evals.filing.measure.logs import FILED_KINDS, PROVENANCE_KINDS

if TYPE_CHECKING:
    from collections.abc import Callable

    from evals.filing.measure.report import RunReport


def _med(values: list[float]) -> str:
    if not values:
        return "-"
    s = sorted(values)
    mid = s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2
    return f"{mid:g} ({s[0]:g}-{s[-1]:g})"


def group_table(reports: list[RunReport]) -> str:
    """The per-group numbers table: one column per (task, cohort, index) group, medians with ranges."""
    groups: dict[tuple[str, str, str], list[RunReport]] = {}
    for r in reports:
        groups.setdefault((r.task, r.cohort, r.index), []).append(r)
    rows: list[tuple[str, Callable[[list[RunReport]], str]]] = [
        ("runs", lambda rs: str(len(rs))),
        ("calls per run", lambda rs: _med([r.calls for r in rs])),
        ("calls to first create", lambda rs: _med([r.first_create_call for r in rs if r.first_create_call])),
        ("usage errors per run (rc/argparse/schema)", lambda rs: _med([sum(r.usage_errors.values()) for r in rs])),
        ("usage errors by class", lambda rs: _merge([r.usage_errors for r in rs])),
        ("write refusals by code", lambda rs: _merge([r.refusals for r in rs])),
        ("crashes (traceback)", lambda rs: str(sum(r.crashes for r in rs))),
        ("failed calls recovered", lambda rs: f"{sum(r.recovered for r in rs)}/{sum(r.failed for r in rs)}"),
        ("find by words / recents / listing", _find),
        ("first find shows the parent", _hits),
        ("entities filed per run", lambda rs: _med([sum(r.new_by_kind[k] for k in FILED_KINDS) for r in rs])),
        ("filed under target / decoy / other / none", lambda rs: _merge([r.parent for r in rs], keys=("target", "decoy", "other", "none"))),
        ("provenance covered (obs, dec, que, ass, opt)", _prov),
        ("entities with excerpts", lambda rs: str(sum(r.with_excerpts for r in rs))),
        ("minutes written + pending cleared", lambda rs: _yes([r.minutes_written for r in rs])),
        ("speakers mapped as the key", lambda rs: _yes([r.speakers_right for r in rs])),
        ("duplicates created", lambda rs: str(sum(len(r.duplicates) for r in rs))),
        ("entities deleted in history", lambda rs: str(sum(r.deleted_in_history for r in rs))),
    ]
    labels = [" / ".join(g) for g in groups]
    lines = ["| metric | " + " | ".join(labels) + " |", "|---|" + "---|" * len(labels)]
    lines += [f"| {name} | " + " | ".join(fn(rs) for rs in groups.values()) + " |" for name, fn in rows]
    return "\n".join(lines)


def _merge(counters: list[Counter[str]], keys: tuple[str, ...] = ()) -> str:
    total: Counter[str] = Counter()
    for c in counters:
        total.update(c)
    names = keys or tuple(sorted(total))
    return ", ".join(f"{k} {total[k]}" for k in names) if names else "0"


def _find(rs: list[RunReport]) -> str:
    t: Counter[str] = Counter()
    for r in rs:
        t.update(r.find_use)
    return f"{t['text']} / {t['recents']} / {t['listing']}"


def _hits(rs: list[RunReport]) -> str:
    asked = [r.first_find_hit for r in rs if r.first_find_hit is not None]
    return f"{sum(asked)}/{len(rs)} ({len(rs) - len(asked)} never searched)"


def _prov(rs: list[RunReport]) -> str:
    return " ".join(
        f"{sum(r.provenance.get(k, (0, 0))[0] for r in rs)}/{sum(r.provenance.get(k, (0, 0))[1] for r in rs)}" for k in PROVENANCE_KINDS
    )


def _yes(flags: list[bool | None]) -> str:
    known = [f for f in flags if f is not None]
    return f"{sum(known)}/{len(known)}" if known else "n/a"


def unit_table(reports: list[RunReport], *, show_pairs: bool = False) -> str:
    """Per task, per unit: the kind each run filed it as, how many runs filed it, kind agreement, agreement with the key."""
    out: list[str] = []
    by_task: dict[tuple[str, str, str], list[RunReport]] = {}
    for r in reports:
        by_task.setdefault((r.task, r.cohort, r.index), []).append(r)
    for (task, cohort, index), rs in by_task.items():
        out += [
            f"\n### {task} / {cohort} / index {index} ({len(rs)} runs)",
            "",
            "| unit | kinds per run | filed by all | kind agreement | right kind | right attribution |",
            "|---|---|---|---|---|---|",
        ]
        for i, first in enumerate(rs[0].units):
            cells = [r.units[i] for r in rs]
            kinds = [c.kind for c in cells]
            filed = [k for k in kinds if k]
            agree = len(set(filed)) == 1 and len(filed) == len(rs)
            attrs = [c.right_attribution for c in cells if c.right_attribution is not None]
            shown = " / ".join(k or "-" for k in kinds)
            pairs = " ; ".join(c.entity or "-" for c in cells) if show_pairs else ""
            right_attr = f"{sum(attrs)}/{len(attrs)}" if attrs else "n/a"
            cols = [
                first.unit,
                shown + (f" [{pairs}]" if pairs else ""),
                f"{len(filed)}/{len(rs)}",
                "yes" if agree else "no",
                f"{sum(c.right_kind for c in cells)}/{len(rs)}",
                right_attr,
            ]
            out.append("| " + " | ".join(cols) + " |")
    return "\n".join(out)
