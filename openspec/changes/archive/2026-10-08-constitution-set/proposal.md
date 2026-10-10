## Why

The owner allowed agents to adjust the constitution, and W10 needs it adjusted
(a2kay-p0h0.92): it tells agents to write a link to an entity that does not exist yet with
its expected id, and the server refuses exactly that in a body. No verb writes
`.a2kay/constitution.md`; editing vault files outside a2kay is not allowed.

## What Changes

- `ontology constitution_set(body)`, CLI only: replaces the vault's constitution, inside the
  write scope, so it is committed like every vault write. An identical body changes nothing.

## Impact

- `routers/ontology.py`, `wire/models.py`.
