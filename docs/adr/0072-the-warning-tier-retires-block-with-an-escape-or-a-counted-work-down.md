---
id: 0072
title: The warning tier retires — a finding blocks the write (with an honest escape) or is a counted work-down item
statement: No warn tier: a finding blocks the write, or blocks unless the writer records an escape, or is a counted work-down list. The doctor fails only on a block; a shadowed name needs shadows.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-10-23
---

# 0072 — The warning tier retires: block with an escape, or a counted work-down

## Context

The owner reads no warnings or info (2026-10-20), so a warning is a rule nobody sees. The Mac deploy (2026-10-21) had the
doctor exit 1 with zero blocking findings: `exit_for` failed on `warn`, the summary said nothing blocked, and the 596
`thread_missing`, 129 `excerpt_missing` and one `shadowed_name` could not be worked down by anyone because they were
neither errors nor lists. The test for a tier is not "is it fixable" but two questions: is a2kay certain the data is wrong,
and can the writer fix it now? A warning was a2kay saying "I am not sure"; the strict answer to doubt is making the writer
say "I checked", recorded, not saying nothing. Old data is a different axis: it never fails someone else's write.

## Decision

1. **Four tiers, no warn.** *normalize*: one possible fix, applied at write, no finding. *block*: certain, the writer can
   fix it now; refused with the fix. *confirm*: a suspicion; blocked unless the writer fixes it or records an escape (a
   named field, never free text where a closed set will do). *work-down*: data from before the rule; a counted `info` row
   in the doctor's `summary`, worked down by an agent step, never a failing exit and never a refusal of someone else's write.
2. **The doctor does not fail on a work-down code; every other warn or block still fails it.** `cli.render.WORK_DOWN`
   is the explicit set that exits 0: shadowed_name, source_lost, source_unpicked, provenance_predates, job_kinds_missing, broken_ref,
   waiting_link, unbound_link, duplicate_body, thread_missing, excerpt_missing, unresolved_deictic (the codes the table below decides as work-down, normalize or
   removed; a test pins the set to the table). A broken reference still fails as before. `info` never fails. Every code
   whose tier is open stays strict (a warn fails) until the owner's verdict lands in the table; relaxing the exit for it
   is part of that ticket. A vault holding only work-down lists exits 0.
3. **`shadowed_name` is *confirm* at write and *work-down* in the doctor.** An alias or handle a write adds that an entity in
   a scope around the entity's parent also answers to (a title, alias or handle; an id alone is not a name) hides it: from inside the
   scope the name means the inner one. The write is refused (`validation_failed`, finding `shadowed_name`, `name`, `hides`)
   unless the entity lists the name in its `shadows` field (a set of strings, on every kind, compared case-folded exactly
   as links resolve: whitespace runs, hyphens, underscores and trailing punctuation are not folded). The refusal's message says so: "pick another name, or if hiding it is intended add 'X' to shadows". Every verb
   that can make the collision runs the check: `create` and its `items`, `update` and its `items` (alias added through
   `add` or `fields`, an old title kept as an alias by a rename, a move that changes the parent and with it the scope and
   the numbered handle). An alias the entity already held is not re-judged by an update that does not move it. An entity
   already holding a shadow is one `info` row in the doctor (`summary.shadowed_name`) until it lists the name in `shadows`
   or drops it.
4. **The table.** "Now" is what is built; "decided" is the tier the owner's verdicts (2026-10-20, bead comments of
   a2kay-6x01.28) and the review of 2026-10-21 reach, where they agree. A code in the last group has a verdict that the
   review contradicts, or none: it keeps its tier until the owner answers the open question.

   | code | now (write / doctor) | decided tier | escape |
   |---|---|---|---|
   | required_field, body_policy, relation_as_field, link_format, link_target, not_an_option, duplicate_member, undeclared_field, invalid_status, invalid_value, missing_section, wrong_type, link_not_found, title_markup, path_link, link_label_mismatch, known_key_in_extra, invalid_id, plugin_not_installed, field_type_clash, frontmatter_parse | block / block | block | none; the refusal names the fix. `body_policy`: the condition's `body: optional`. |
   | duplicate_entity | block / block | block | update the twin instead; `find` first |
   | duplicate_alias | block / block | block | pick another name |
   | **shadowed_name** | **block at write / info** | **confirm at write, work-down in the doctor** | **`shadows: [name]` on the entity** |
   | source_lost | info / info | work-down | the reason is the entity's own statement |
   | source_unpicked | info / info | work-down | a `source_lost` that names candidate records: pick one into `derived_from` |
   | provenance_predates | info / info | work-down | the migration's stamp; replace it with a record or a reason |
   | job_kinds_missing | info / info | work-down | register the kind |
   | type_coerce | doctor only, warn | block + work-down | fix the value; a write that sends one is `wrong_type` |
   | schema_drift | doctor only, warn | block after migrate | `a2kay migrate` |
   | type_mismatch, schema_shape_mismatch | doctor only, warn | block | fix the path or the schema |
   | id_written_twice | doctor only, warn | normalize | drop the copy; the file name holds the id |
   | broken_ref, waiting_link, unbound_link | warn / warn | work-down (pending older than a window is listed) | a forward link is a supported flow |
   | **escaped_quote** | **normalized at write, no finding; the check is gone** | **normalize** | **none needed** |
   | near_duplicate | warn after the write / warn | confirm | `same_as` or `distinct_from` (a2kay-6x01.25) |
   | quote_not_found | warn / warn | confirm | fix the quote, or mark it translated or paraphrased |
   | duplicate_body | warn after the write / warn | removed | a template body is legitimate |
   | expired | doctor only, warn | open question | |
   | novelty_unchecked | warn / n.a. | open question | |
   | composition_unknown_type, pattern_cardinality_mismatch | ontology load, warn | open question | |
   | **thread_missing** | **info (doctor), not told at write; chat and email: `required_field`** | **block (chat, email) / work-down (call, meeting)** | **`thread: unknown` (chat, email; the reserved value, a2kay-6x01.51); a call or meeting needs nothing** |
   | **excerpt_missing** | **info (doctor), not told at write; a new gap on a conversation blocks** | **block (new judgement citing a conversation) / work-down (old)** | **`no_excerpt`: one of `not_quotable`, `translated`, `paraphrased`, `source_unavailable`** |
   | **unresolved_deictic** | **info (doctor); a write refuses an observation title that has one** | **block (new observation title) / work-down (old titles, any other kind's value)** | **rewrite the title; no escape field** |
   | unplaced_file | doctor only, warn | open question: normalize has no unique fix | |

   Retiring a row of the open groups is its own ticket: each needs the owner's answer first, a backfill step for the
   old data, and the escape as a closed set.

5. **The owner's answers of 2026-10-23** (a2kay-6x01.28), one commit per code:
   - **`thread_missing`.** Only a chat or an email needs a thread (the conversation's `medium` says which media make one
     meaningful): `thread` is required, else `required_field` refuses the write
     (create, `items`, update, update `items`). A source that carries no thread writes the reserved value `unknown`
     (trimmed, case-insensitive; one constant, `UNKNOWN_THREAD` in `core/schema.py`): no second field, by the owner's
     decision of 2026-10-27 (a2kay-6x01.51; first built as a `thread_unknown` field, retired the same week). The refusal
     says so in one sentence. A call or meeting needs nothing: the default medium is `call`, 595 of 601 old
     conversations have no medium, and inventing a thread from the event title would be a made-up one. The old ones, and
     every conversation whose thread is `unknown`, are the doctor's counted `info` row (`summary.thread_missing`): the
     work-down list of threads to fill in when known, not told at write. `unknown` is no chat: the overlap and
     fuller-version guards of ADR 0065 skip it, so conversations of unknown thread never clash with each other. An old
     chat or email with no thread is refused by an update like any other missing required field.
   - **`excerpt_missing`.** A write that brings a cited conversation holding a transcript with no excerpt is refused, for an
     observation and for each of the four judgement kinds (decision, question, assessment, option), in `create`, its `items`,
     `update` and its `items`. "Brings" means the write adds the gap: an update that leaves an old gap alone is not refused
     for it (the finding is compared with the entity as stored). The escape is `no_excerpt`, ONE reason from a closed set,
     validated like any enum, on the five kinds and left out of their contracts (`ESCAPE_FIELDS`): `not_quotable` (the record
     has no passage that says it), `translated` (the quote would be in another language), `paraphrased` (the entity restates
     rather than quotes), `source_unavailable` (the record's text cannot be read now). Never free text. A cited source or doc
     with a written projection and no excerpt is not refused: the doctor counts it (info). The old gaps (about 129 on the
     real vault) are the doctor's counted `info` row (`summary.excerpt_missing`).
   - **`unresolved_deictic`.** Only a new observation title that leans on where it was said (`they`, `next week`, `this call`)
     is refused, in `create`, its `items`, `update` (a rename) and its `items`; the finding is compared with the entity as
     stored, so an update that leaves an old title alone is not refused. The check is heuristic and about 70 % of its
     assessment hits were false, so any other kind's `standalone` value stays a counted `info` row (`summary.unresolved_deictic`),
     told to the writer but never refusing. The fix is the rewrite; there is no escape field.
   - **`escaped_quote`.** A `\"` outside code is written `"` before the body is stored (`content_checks.plain_quotes`),
     whatever verb brought the body: `create`, its `items`, `update` (`body`, `edits`, `body_file`) and its `items`,
     `admin profile_set` and the spoke's `write_distilled` overlay. The verbs normalise ONCE, right after the body is
     read (`body_file`) or edited, so the retry fingerprint, the mention check and the store all see the text that is
     stored; the stores normalise again as a backstop (idempotent) for the callers that do not pass a verb. A retried
     create is therefore deduplicated (`changed: false`) and not refused `id_exists`. `body_sha256` is the hash of the
     STORED body, so a client that hashed its own un-normalised text gets a different hash back; the server never
     compares a client hash (there is no `if_match` on a body), the hash it returns is the one to keep. No finding, no
     warning, so the `CheckName` is removed. Inline code and code fences are untouched; `\'` is valid markdown and
     stays. `\\"` (two backslashes, a quote) and `\\\"` are left alone on purpose: an even run is a real escaped
     backslash, and telling a doubly escaped quote from one is a guess the writer, not the server, can settle. Idempotent,
     so a resend of the same text changes nothing. A core kind file that still overrides the retired check name in
     `validation_overrides` is refused at load by name (a pydantic error naming `escaped_quote`): core keeps no shim for a
     retired name (constitution article 11); the author drops the key. No shipped kind, and no vault the repo knows of,
     carries it.
   - **Not decided here: `expired`, `novelty_unchecked`, `composition_unknown_type`, `pattern_cardinality_mismatch`,
     `unplaced_file`.** They keep their tier (strict: a warn fails the doctor). Their tiers are decided from a week of
     real-vault doctor counts; revisit 2026-10-30.

## Consequences

- The doctor's exit code means "something that is not a work-down list is wrong". The numbers on the work-down rows are the
  owner's list.
- Known gaps: `files/reid.py`, direct file edits, migrations and the frontmatter an `attach` or `body_file` write brings
  skip the write check; the doctor counts what they leave as info. A `shadows` entry can be removed later without
  re-judging, and a stale entry (naming nothing hidden any more) is accepted silently.
- `shadows` is on every kind (the `base` fields), so a hiding alias is the only name collision with an escape; a duplicate
  alias in one scope has none, because there the link is ambiguous, not merely hidden.
- Bodies the write check does not see: `feedback` records (`feedback_store`, not entities), an attachment's text
  (`write_projection`'s converter output, an appended transcript: bytes the owner's tool or the converter wrote), `files/reid.py`,
  direct file edits and migrations. The doctor no longer counts a `\"` in them.
- A move or a rename can now be refused for a name the entity already held, when the new scope makes it hide something; the
  refusal names the name and the entity it hides.
- A bare `shadows` entry does not say why. If it turns into a stamp, make the reason part of the field (as `source_lost`
  has become), not before there is a measure.

## Rejected

- Keeping `warn` for "advice": it is the rule nobody sees (the owner's reading).
- Blocking every shadowed name with no escape: a project's own alias for a person's team name is sometimes exactly what the
  author means.
- Failing the doctor on the existing shadowed name: an old entity is never someone else's refusal.

## History

- 2026-10-23: accepted with a2kay-6x01.28 for `shadowed_name` and the doctor's exit code; the other tiers are the table.
