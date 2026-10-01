## Why

An agent that reads an entity with attachments, edits one field and sends the whole
`frontmatter` back was refused with `server_owned_key`: the read puts `attachments` in
`frontmatter`, and an update naming it was refused even when it was the list just read.
Owner decision 2026-10-01: data sent back unchanged is no change — no refusal, no event.

## What Changes

- `entity.update` drops an `attachments` key equal to the stored attachments and refuses
  any other value, as before.

## Capabilities

### Modified Capabilities

- `entity-crud`: "Server-owned values are not fields" — unchanged attachments pass.

## Impact

- `routers/entity.py` (the wire mapping). Goes away with `mcp-wire-v2`, which takes
  attachments out of `frontmatter`.
