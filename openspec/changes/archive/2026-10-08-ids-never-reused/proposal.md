## Why

mcp-feedback r4 §6: `capture/386` was created, deleted, and created again. A minted id was the
highest existing id + 1, so deleting the newest entity freed its number, and git history held two
unrelated entities under one ref. Bead a2kay-p0h0.75.

## What Changes

- A delete of a numeric-id entity records the highest deleted id per type in
  `.a2kay/retired-ids.json`, committed with the delete; minting starts above it.

## Impact

- Spec: entity-crud "Create entity resolves file pattern from schema".
- Code: `services/files/placement.py`, `services/files/store.py`.
