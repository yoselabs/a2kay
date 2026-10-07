## Why

mcp-feedback r6: a create whose attachment was refused (path not allowed, type not allowed) returned
the error but left the entity written, without the attachment; each retry left another. The attach
ran after the entity was written. A symlink refusal named the link's own path, which is inside an
allowed folder, not where it led.

## What Changes

- `create` and `update` read and check an attachment (allowed folder, a file, size, name, media type)
  before anything is written, and store those bytes.
- A refusal of a path that resolves elsewhere names where it resolves to.

## Impact

- Spec: entity-attachments (new requirement).
- Code: `routers/entity.py`, `services/files/attachments.py` (`read_local_file`).
