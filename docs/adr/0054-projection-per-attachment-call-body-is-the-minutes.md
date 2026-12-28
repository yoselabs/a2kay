---
id: 0054
title: Every convertible attachment gets its own Markdown projection; a call's body is its minutes
statement: Each convertible attachment, on any kind, gets a committed, indexed {name}.md projection beside it; a body is never a projection; a call's body is our minutes, its transcript an attachment.
concerns: [attachments]
status: accepted
decided_by: owner
updated: 2026-10-17
---

# 0054 — Every convertible attachment gets its own Markdown projection; a call's body is its minutes

## Context

ADR 0033 let a kind declare a projection: `doc` named the attachment role that fed its body, and the job wrote the
converted Markdown into a managed region of that body. The owner's vault, measured 2026-10-17
(`reports/grill/records-and-calls.md`), showed the cut was wrong: 43 entities ever projected and 133 docs whose body is one
pointer sentence; a source's PDF, an inbox item's dropped file and a call's transcript had no readable mirror at all,
because only one kind could project. The body did two jobs on a call: 386 calls held our minutes followed by the full
timestamped transcript, and the job that had a slot for neither put the transcript in an attachment and wrote a sentence
apologising for it. A summary is a new work; a format conversion is the same work in another format. Putting the second
into the first's body is why no body could say which it was.

## Decision

1. **Projection is per attachment, blind to the kind** (owner, D2). Every attachment whose format a converter reads (the
   shelf's `convert-md`: pdf, docx, pptx, xlsx, html, the legacy office formats) gets a **projection file**, `{name}.md`, in
   the same attachments folder, whatever entity holds it. Its manifest entry carries `projection: {status, file, engine,
   fidelity}`: `pending` when stored, `done` once written, `failed` with the converter's reason, `none` (`no_converter`)
   for a binary nothing reads. A text attachment reads as itself and has none. The same bytes attached again keep their
   projection; new bytes start over.
2. **A projection file is committed, synced and indexed, server-written and event-free.** Another machine reads the deck
   without running a converter; search finds a file by what it says, under its entity (a passage names the attachment).
   The `project-attachment` job writes it through the spoke-only `write_projection`, which publishes no change event, on
   any create or update that left one pending and on its hourly sweep. No attachment may take a projection's name.
   `attachment(ref, name, format="text")` serves a binary's projection in line windows, refused with the projection's
   status until it is written.
3. **The body is never a projection.** `ProjectionSpec`, a kind's `projection:`, the body policy `derived`,
   `meta.projection` / `projection_status` and the managed region are gone. A doc's body is what we say about the file.
4. **A call's body is our minutes; its files are records.** The guidance names the sections (Summary, Decisions &
   agreements, Action items, Key facts) and the body stays `expected`, empty only under `minutes: pending`. The transcript is
   an attachment with role `transcript` (`{id}.transcript.md`). `records` (inline kind `record`: `file`, `kind`, `stored`,
   `produced_by`, `produced_at`) lists the call's files, a recording not kept as `stored: false`; `speakers` (inline kind
   `speaker`: `label`, `person`, `basis`) maps a transcript label to a person. `audio`, `transcriber` and `transcribed_at`
   are gone. `participants` stay the raw names, `people` the matched persons.
5. **Vault format 3** (ADR 0051). `a2kay migrate` (`a2kay_migrations/recordings/records.py`) moves a call's inline transcript to its
   transcript attachment (or gives an attachment already holding it the role), drops the pointer sentence, turns `audio` and
   `transcriber` into `records` and `extra.speakers` into `speakers`, marks a call left without minutes `minutes: pending`;
   writes each projection region into its attachment's projection file; schedules every other convertible attachment
   (`pending`, written by the job's sweep: the migration converts nothing); removes `projection:` from the vault's kind
   files; and replaces a copy of the job that still wrote the region.

## Consequences

- An agent makes one more call to read a deck's text (`attachment(format="text")`); a 167 KB transcript or a 90-page
  contract is read in windows, never swallowed with the entity.
- Projection runs off the write path, so a fresh attachment is `pending` for up to a sweep when no job runtime serves the
  vault. An image-only PDF projects `failed` (`empty_output`): OCR and page images are a later projection format.
- Not built here: the attachment role `source` -> `original`, `note` on `excerpt` and link properties, the doctor's
  `quote_not_found`, extracted images (`{name}.assets/`, which `convert-md` would have to grow), and reclassifying the
  `research-source` docs. `records` is a plain inline list; no link-properties engine work was needed for it.

## History

- 2026-10-17: accepted (owner D2 on the records-and-calls design, a2kay-6x01.18); amends ADR 0033 (a kind no longer declares
  a projection) and the call kind of ADR 0043.
- 2026-12-03: `record` gains an optional `locator` (ADR 0095); the projection rules are unchanged.
