## Why

`lean-l0-ontology` (shipped 2026-07-23) left `stats` as the second-largest L0 section
at 584 chars, and measured why: `per_type` lists **every registered kind**, so on a
fresh vault it emits 18 lines of `count: 0`. That is the next budget lever, and it is
also worse information than the alternative — a zero-count line tells a cold agent what
the vault *could* hold, which the `ontology` menu already covers, not what it *does*.

Small, self-contained, needs no vault write and no new decision. It is exactly the
"strictly better information that also costs fewer bytes" follow-up the last change
logged.

## What Changes

- `stats.per_type` SHALL report only kinds with a non-zero node count. `nodes_total`
  and `broken_refs` are unchanged, and the sum invariant (`per_type` counts sum to
  `nodes_total`) still holds — it holds *more* obviously, since there are no zero rows
  padding it.
- No model change: `TypeCount` and `StatsSection` are untouched. This is a filter in
  the one assembler.

## Impact

- `services/discovery.py` (`stats_section`).
- `openspec/specs/discovery-handshake` — the taxonomy line and the "stats reflect the
  live graph" scenario describe per-type counts and want a word on the zero-omission.
- No verb, schema, or MCP-surface change.
