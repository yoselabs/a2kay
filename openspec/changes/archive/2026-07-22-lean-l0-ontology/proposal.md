## Why

The L0 `intro` manifest has a char ceiling standing in for its ~400-token target, and
that ceiling has now been raised **three times** (4517 → ~6300 → 6500 → 6800). Two
consecutive changes have paid a design tax to it rather than fix it:

- `attachment-ingestion` had to keep the `inbox_file` kind's `when_to_use` to one
  deliberately short line to protect the budget;
- `reactive-verification` measured its `verification` section at 6979 against a 6800
  ceiling with a *single* pending proposal, and had to become count-only at L0.

Both were the right local call and both treated a symptom. Measurement names the actual
cause:

```
TOTAL 6291                      ontology       3675   (58%)
                                where_to_look  1036   (16%)
                                everything else 1580   (25%)
```

**75% of the connect-time manifest is the type menu**, and it grows with every kind the
ontology gains — 18 today. Every future connect-time surface has to argue for its bytes
against the wrong opponent, and the next kind added shrinks the budget for everyone.

## What Changes

- **Merge `where_to_look` into the type line.** Both sections list all 18 type names; the
  location is a per-type fact and belongs on the type, not in a parallel array keyed by
  the same names. `TypeLine` gains `location`.
- **Tier the structural detail.** `shape`, `required_relations`, and `composition` move
  to L1 (`detail=True`). They are not routing information — an agent choosing a kind
  needs *what it is for* and *where it lives*; it needs cardinality once it is writing,
  which is `ontology.describe`'s job.
- **Drop the standalone `where_to_look` from the default manifest**, since its content
  now rides on the type line. It is still returned when explicitly requested by name or
  at L1, so nothing that asks for it loses it.
- **Lower the ceiling to 5000 and pin the composition.** A budget that only ever moves
  up is not a budget. The test asserts the type menu's share, so the next regression is
  attributed rather than absorbed.

Measured effect: the type menu goes 4711 → 2796, and the manifest 6291 → ~4376 — below
where it stood before the three bumps.

## Impact

- `services/discovery.py` (`ontology_section`, `where_to_look_section`),
  `routers/responses.py` (`TypeLine`), `routers/meta.py` (section assembly).
- `openspec/specs/discovery-handshake` — the section taxonomy and the type-menu
  requirement both describe the current shape and need amending.
- No ontology, schema, or verb change. The MCP surface is untouched.
- L1 (`detail=True`) is a strict superset of today's L0: nothing is removed from the
  manifest, only moved to a tier or onto a neighbouring field.
