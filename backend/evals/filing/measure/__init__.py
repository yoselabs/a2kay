"""Measure a filing-eval run from what it left: the vault, `calls.log` and `out.log`.

The numbers are the ones `filing-eval-2.md` counted by hand, counted here by code from files, never
from an agent's own account of itself. Two halves:

- parsers of the two logs the wrapper (or the MCP tap) writes: `parse_calls_log`, `parse_out_log`,
  `classify_error`, `classify_find`, `normalize_verb`, `recoveries`. Pure, tested in the gate;
- `measure_run`, which adds the vault: new and changed entities against the baseline written at
  `prepare`, kinds against the answer key, provenance, duplicates.

`out.log` holds one block per call: `=== rc=<code> args=<arguments>` then the output. `calls.log`
holds one line per call: the arguments, each followed by a NUL byte (so an argument with a newline
in it survives), then a newline.
"""

from __future__ import annotations

from evals.filing.measure.logs import (
    FILED_KINDS,
    PROVENANCE_KINDS,
    Call,
    classify_error,
    classify_find,
    load_calls,
    normalize_verb,
    parse_calls_log,
    parse_out_log,
    recoveries,
)
from evals.filing.measure.report import RunReport, measure_run
from evals.filing.measure.tables import group_table, unit_table
from evals.filing.measure.units import UnitResult, pair_units
from evals.filing.measure.vault import Entity, hash_tree, read_entities, refs_of, split_frontmatter

__all__ = [
    "FILED_KINDS",
    "PROVENANCE_KINDS",
    "Call",
    "Entity",
    "RunReport",
    "UnitResult",
    "classify_error",
    "classify_find",
    "group_table",
    "hash_tree",
    "load_calls",
    "measure_run",
    "normalize_verb",
    "pair_units",
    "parse_calls_log",
    "parse_out_log",
    "read_entities",
    "recoveries",
    "refs_of",
    "split_frontmatter",
    "unit_table",
]
