## Why

a2kay-p0h0.70: a link field naming no entity yet is kept as text on purpose (it binds when one
appears), warned once at write (`unbound_link`), then invisible: `broken_refs` counts only body
`[[links]]`. A name that never binds waited unseen forever, and a forced delete used to leave such
names behind (fixed in write-integrity-r3). A scan of the live vault on 2026-10-08 found none left:
6,702 field links, all bound, and no deleted ref or title re-bound to another entity.

## What Changes

- `validate_vault` lists each waiting link field as a `waiting_link` finding (warn) naming the
  entity, the field and the text; `summary.waiting_link` counts them. Not a broken ref.

## Impact

- Spec: graph-index (new requirement). Code: `graph_store.waiting_refs`, `routers/graph.py`.
