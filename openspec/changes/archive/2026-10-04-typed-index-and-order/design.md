## Context

`02-time-and-order.md` §5.1–5.2 and `04-loud-closed-world.md` §4.1 designed this; a spike
built it additively on today's `graph_query` (no rename, no wire break for callers that send
no `order`). The store stays ontology-free: the router compiles `where`/`order` against the
ontology into typed predicates the store binds as parameters.

## Decisions

### D1. Typed columns beside the text

`node_prop(node_uri, key, value, num, t_lo, t_hi)`. The text column keeps equality and list
membership working as before; the typed columns serve ranges and order. The type comes from
the declaration, never from what YAML guessed: a `string` field holding `2026-07-09` stays
text. An ordered enum is stored as its rank, so `strength>=asserted` compares ranks.

### D2. A time is a span

`core/time_interval.interval()` turns `YYYY`, `YYYY-MM`, `YYYY-MM-DD` and an instant into a
naive-UTC half-open span. A timezone-aware value is converted to UTC, never bound with its
offset (the prototype's +3 h shift). Semantics: equality on a time is overlap
(`{"date": "2026-07"}` is July); `>=` and `<` compare span starts; `>` is after the whole span;
`<=` starts before it ends.

### D3. `when` is a virtual field

A kind lists its domain-time field(s) under `time:` (a string or a list; each must be a
declared `datetime`; validated by the meta-schema). The indexer writes `node.when_lo`,
`when_hi`, `when_source`: the first non-empty `time:` field, else `created`. `when` can be
filtered and ordered across kinds. `when` is reserved as a field name so no kind can shadow
it. `when_source` is on the row only when the fallback was used.

### D4. Loud closed world on read

`QueryShape` collects the filterable fields of the kinds in scope (one kind, or the union of
all, inline kinds included). Each `where` entry is checked and typed; every refusal is
collected and raised at once. Without `type`, a field of any kind is accepted; a field
declared with different comparison types across kinds compares as text, and a range on it is
refused (`bad_operator`). `extra` is refused (`not_filterable`): querying the junk drawer
would make it permanent; the fix is to lift the key into a declared field.

The error code is `details.reason`, using today's envelope. error-catalogue moves it to a
catalogue `code`.

### D5. Keyset paging bound to the query

Sort is `(value, uri)` with missing values last; `total` runs the same FROM/WHERE as the
page. The `k2.` cursor carries `{v, u, f}`: last value, last uri, and an 8-hex fingerprint of
the query (type, parent, links, where, order, transitive). Not signed: it carries only a
position, and every page re-applies the request's filters; the mismatch, not forgery, is the
real bug.

### D6. Schema v18

`node_prop` is dropped and recreated with its typed columns, `node` gains the time columns
by guarded `ADD COLUMN`, and every `content_hash` is cleared so the next boot re-derives
every entity once (graph-index "Upgrading the graph re-derives every entity once").

## Not done

- Default order `-when`: meaningless until the migration restores real dates (C4).
- `active` rollup, natural `id` sort, `updated` not bumped by maintenance writes, `restamp`.
- `field_schema` still refuses `2026-07` on write; the index parses it if a file has it.
- Link-field values in `where` compare as text (`link_unresolved` / `ambiguous_ref` not
  built); no `did_you_mean` on `unknown_type`; no `structure` block on refusals.

## Measurements

- Tool list: 20,885 → 21,065 B (+180); `graph_query` 2,116 → 2,296 B.
- Bench q09 ("five oldest untriaged captures"): returns `[46, 11, 26, 35, 18]` against truth
  `[50, 46, 11, 26, 35]`; `capture/50` has its arrival only in `extra.k_frontmatter.date`, so
  its `when` is the migration stamp. 20 of 60 captures are like this.
