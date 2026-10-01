## Why

Changing one item of an inline list (adding a rejected document to one statement) means sending the
whole `statements:` list back through `update`, and an agent that rewrites the list can drop or
alter its siblings; `evidence_dismissal.py` exists only to avoid that. Writes also take an optional
`if_version`, so a stale write goes through whenever the agent forgets it. Decided with Alex
(2026-10-01): items merge by their key (the strategic-merge idea: merge-patch plus keyed lists), and
the version is required.

## What Changes

- **Items merge by key.** A list of an inline kind sent to `update` is merged item by item, matching
  each sent item to a stored one by the kind's key (`id`, else the key field, e.g. a statement's
  `content`). A matched item has the sent fields replaced; an unmatched one is appended; items not
  sent are unchanged. Removing an item is `{key…, "$delete": true}`.
- **`version` is required on update** (renamed from `if_version`). A stale version is refused and the
  error carries the current entity, so the agent redoes its edit without another read.
- `evidence_dismissal` becomes an ordinary keyed update.

## Capabilities

### Modified Capabilities

- `entity-crud`: keyed item merge.
- `optimistic-concurrency`: the version is required.

## Impact

**BREAKING** for callers that update without a version (the CLI, jobs, tests). Wire field rename
lands with `mcp-wire-v2`.
