## Why

Several things need a decision only the owner can make: a document that may back a claim (evidence
matching), a dropped file to classify (drop folder). Each grew its own surface: a proposals table,
an `intro` `verification` section, an `inbox` section, two doctor findings. Moving matching into a
pack job (a2kay-dhl) would need yet another. Decided with Alex (2026-10-01): one core mechanism,
the **ask** — a question from the system to the owner, answered, never edited.

## What Changes

- **Core kind `ask`.** Fields: `question`, `about` (`list[link[any]]`), `context` (body),
  `options` (allowed answers), `answer`, `asked_by` (the job or engine part that asked). Stored as
  a file in the vault (`Asks/`), so it syncs to every device. Excluded from search. The asker reads
  the answer, applies it, and deletes the ask.
- **Answering is an ordinary update:** `update(ask, version, fields={answer: "reject"})`. No new tool.
- **`intro` shows open asks** (count at L0, list at L1), replacing the `inbox` and `verification`
  sections.
- **Notices on tool results.** A session remembers when it was last told about asks. A tool result
  carries one line, once, when an ask newer than that exists (`1 new ask: <question>`), and at most
  every 30 minutes a reminder of the open count. Nothing otherwise.
- **The drop folder asks.** An adopted file creates an ask ("what is this?") instead of being
  surfaced by `intro` and the `unlinked_inbox` finding. It is the second asker, before the evidence
  matcher.

## Capabilities

### New Capabilities

- `asks`: the ask kind, answering, notices.

### Modified Capabilities

- `attachment-inbox`: triage through asks.
- `discovery-handshake`: an `asks` section replaces `inbox` and `verification`.

## Impact

`unlinked_inbox` and the `inbox` section are removed; `verification` is removed by
`evidence-matching-job`.
