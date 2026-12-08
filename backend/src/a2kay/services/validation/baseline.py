"""The ratchet baseline (two-gate-validation D-2, D-3): the accepted block violations of a vault, read and written as one YAML file."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


# Written like frontmatter: comments kept, the same indent, a double-spaced string quoted.
_YAML = round_trip_yaml()


# The ratchet baseline maps a vault-relative path to the tuple of accepted,
# pre-existing block-severity check names on that node (D-2).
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
    """Load the ratchet baseline read-only; a missing file yields an empty map.

    Never mutates ``path``. A malformed/empty file loads as empty (fail-open on
    the ratchet: a broken baseline grandfathers nothing, so the gate stays strict).
    """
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
    """Overwrite the baseline file with ``mapping`` (D-3 seed/re-tighten).

    Only the seed verb calls this; gate evaluation is strictly read-only.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {rel: list(mapping[rel]) for rel in sorted(mapping)}
    # Rendered fully, then written atomically. This file is the RATCHET: a torn
    # write loses the grandfathered findings, which un-grandfathers the whole vault
    # and turns every pre-existing warning into a gate failure at once.
    buf = io.StringIO()
    _YAML.dump(ordered, buf)
    atomic_write_text(path, buf.getvalue())
