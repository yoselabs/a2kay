## Why

mcp-feedback r9: a refused delete listed a claim twice as the same `{ref, text}` — one entry its
`evidence` field, the other a body link — and its hint offered only `update(edits=…)`, which cannot
remove a field link.

## What Changes

- Each `details.links` entry carries `via`: `body` or `field:<name>`. The hint names `edits` for a
  body link and `fields`/`unset` for a field link. The always-empty `details.referrers` is dropped.

## Impact

- Spec: entity-crud. Code: `routers/entity.py`.
