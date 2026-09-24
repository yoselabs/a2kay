## Why

`body-links-are-mentions` settled what a body `[[link]]` *is* — prose naming something,
stored as `edge_type='mention'`, never a gate failure. It left the follow-on question open:
some of those mentions are not prose at all. They are a relation the schema has no field
for, so the author wrote it in a sentence because there was nowhere else to put it.

The rejected way to find those was a warning — "you expressed a typed relation in the
body". A warning nobody reads is noise, and it presumes the schema is already right. The
mention edges are themselves the evidence, and they can be read after the fact without
interrupting anyone.

Measured on the live graph, the signal is clear once two numbers are put side by side:

| source → target | coverage | mentions per source |
|---|---|---|
| `register_item` → `person` | 0.52 | **1.00** |
| `artifact` → `artifact` | 0.50 | 3.00 |
| `journal` → `artifact` | 0.45 | 7.40 |

All three are frequent. Only the first is a missing field: half of all register items name
a person, and each names *exactly one*. That is a `1` or `0..1` relation written in prose.
The other two are frequent because prose cross-references are frequent — many targets per
source, which is what a mention legitimately looks like.

## What Changes

- Add a read-only `graph.mention_clusters` verb (CLI surface) reporting mention edges
  grouped by `(source type, target type)`, excluding any pair that already has a typed
  edge between the same two entities — those are already modelled.
- Each row carries `sources` (distinct entities of that type doing the mentioning),
  `of_type` (how many entities of that type exist at all), `coverage` = sources / of_type,
  `mentions`, and `per_source` = mentions / sources.
- `min_sources` (default 5) suppresses the long tail; ordered by `coverage` descending,
  then `per_source` ascending, so the missing-field shape rises.

**No score.** The report publishes the two numbers and says what the shape of a missing
field looks like; it does not collapse them into one invented figure the reader cannot
argue with. Deciding that `register_item` needs a `person` field is a schema change made by
a human, and this verb only tells them where to look.

## Impact

- New verb on the graph surface; no existing behaviour changes. Read-only: no gate, no
  warning, no write.
- Spec touched: `graph-index`. Bead: `a2kay-ruf`.
- Depends on `edge_type='mention'` existing, so it lands after `body-links-are-mentions`.
