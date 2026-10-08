## Why

mcp-feedback r8. A deleted slug id went to the next entity with the same title, so a link to the
old ref written outside the vault (memory files, the build repo) reached unrelated content
(a2kay-p0h0.86). A refused delete reached the agent as its message only: Claude Code shows the text
of a failed call and drops `structured_content`, so no error's `hint` or `details` ever reached an
agent (a2kay-p0h0.87).

## What Changes

- A deleted slug id is recorded in `.a2kay/retired-ids.json` (a list per slug-named kind). A slug
  minted from a title skips past them (`-2`, `-3`…); an explicit id that a deleted entity held is
  refused `id_exists`. Numeric kinds keep their highest-number mark; an explicit number is not refused.
- An error's text is its message, then `Hint: …`, then `Details: <json>`, the details cut at 2,000
  characters in the text and kept whole in the envelope.

## Impact

- Specs: entity-crud, mcp-surface (new requirements).
- Code: `services/files/placement.py`, `services/files/store.py`, `mcp/server.py`.
