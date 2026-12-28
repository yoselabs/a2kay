from __future__ import annotations

import io
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


_YAML = round_trip_yaml()


Baseline = dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class GateViolation:
    """A NEW block-severity violation surfaced by the sync-gate (D-1/D-2).

    Identity is the pair ``(path, check)`` — message text may vary run to run, so
    the baseline (and every equality here) keys on the stable pair only.
    """

    path: str
    check: str


def load_baseline(path: Path) -> Baseline:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        raw = _YAML.load(fh)
    if not isinstance(raw, dict):
        return {}
    out: Baseline = {}
    for rel, checks in cast("dict[object, object]", raw).items():
        if isinstance(checks, list):
            out[str(rel)] = tuple(str(c) for c in cast("Sequence[object]", checks))
    return out


def write_baseline(path: Path, mapping: dict[str, list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {rel: list(mapping[rel]) for rel in sorted(mapping)}
    buf = io.StringIO()
    _YAML.dump(ordered, buf)
    atomic_write_text(path, buf.getvalue())
