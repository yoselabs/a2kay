Tests-first (AGENTS.md §2). One-assembler change; `make check` green at the end.

Follow-up logged by `lean-l0-ontology`: `stats` is the 2nd-largest L0 section (584
chars) because `per_type` lists all 18 kinds including the ones at `count: 0`.

## 1. Non-zero per_type

- [x] 1.1 Test: a vault with entities of some kinds reports `per_type` rows only for
      those kinds — no `count: 0` row for a registered-but-unused kind — while
      `nodes_total` still counts every node and the rows still sum to it.
- [x] 1.2 Test: an empty vault reports `per_type == []` and `nodes_total == 0`.
- [x] 1.3 Filter zero-count kinds out of `stats_section`.

## 2. Close out

- [x] 2.1 Update `docs/backlog.md`: mark the stats-trim follow-up done with the measured
      before/after. **Empty-vault manifest 4686 → 4149; stats 584 → 47.**
- [x] 2.2 `make check` green, no carve-outs.
