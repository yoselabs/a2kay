## Why

The drop folder is a synced conveyor into the vault: the adopt sweep copies each file's
bytes into an `inbox_file` entity and, by design, never deletes the source. That leaves
the owner holding a folder they are *meant* to clear as housekeeping — but with no
receipt telling them what has actually been captured, so clearing it is an act of faith.

The vault already records the answer: every `inbox_file` stores the `origin_path` it was
adopted from. It is simply not surfaced back. Threading it onto the triage line turns the
`intro` inbox section into a cross-reference against the folder — each pending file paired
with the path it came from — so the owner can see at a glance what is safe to delete.

Small, self-contained, no vault write, and it closes the one real gap in a feature that
otherwise works: capture with no acknowledgement.

## What Changes

- `UnlinkedInboxFile` (the shared triage scan) gains `origin_path`, read from frontmatter.
- `InboxFileLine` (the `intro` inbox section) gains `origin_path`, so the receipt is
  visible where the owner already looks.
- No change to the sweep, the entity, `validate_vault`, or the MCP surface. This surfaces
  a value the vault has stored since `attachment-ingestion` shipped.

## Impact

- `core/inbox.py` (`UnlinkedInboxFile`, `unlinked_inbox_files`), `routers/responses.py`
  (`InboxFileLine`), `services/discovery.py` (`inbox_section`).
- `openspec/specs/attachment-inbox` — the triage requirement describes what the `inbox`
  section lists.
- A fuller "every adopted file, any status" ledger (an admin verb) stays a backlog note:
  the triage line covers what is pending, and a classified file leaving the triage list
  is itself the signal that it is fully processed.
