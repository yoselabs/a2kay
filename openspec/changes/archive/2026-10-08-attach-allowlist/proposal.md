## Why

mcp-feedback r3 §5, re-confirmed in r5: `attach.local_file` read any file the server process could
read. The only gates were "is a file", size and MIME type; a `../` path and a file under `/private/tmp`
were accepted. One prompt-injected agent call could put `~/.ssh/config` or a `.env` into the vault, a
git repository that syncs, where history keeps it after the entity is deleted. Bead a2kay-p0h0.81.

## What Changes

- `attach.local_file` reads only from the vault, `~/Documents/Drop`, `~/Downloads` (owner decision
  2026-10-08) and the inbox folder the login item configures. `A2KAY_ATTACH_DIRS` replaces the two
  default folders.
- The path is resolved first (`..` and symlinks followed); a path outside every allowed folder is
  refused `attachment_path_not_allowed`, naming the allowed folders, before the file is opened.
- The create fingerprint's early read of the file obeys the same rule.

## Impact

- Spec: entity-attachments (new requirement).
- Code: `services/files/attachments.py`, `routers/entity.py`; tests allow their tmp root.
