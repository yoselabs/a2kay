---
id: 0055
title: An observation is one dated, attributed act that names its source; filed by month, never merged
statement: An observation passes five tests, cites its record, is filed by month; one speaker's repeat updates it, another's restates it; create lists near matches and never merges; a decision may be tentative.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-10-17
---

# 0055 — An observation is one dated, attributed act that names its source; filed by month, never merged

## Context

ADR 0053 renamed `signal` to `observation`, but the kind still said only "happened, said or measured on a date". The
grilling (`reports/grill/observation-final.md`, building on `signal-theory.md`, `signal-volume.md`,
`ontology-foundations.md` and `provenance.md`) found three costs of that vagueness. Agents filed an owner's statement
as an assessment, a decision or an observation depending on the run. `nature` mixed how a fact was got (a measurement)
with its force (an ask, an announcement), so it could not be read either way. And volume: one project held 739
observations in ten weeks, all in one flat folder, with repetitions of one point filed again and again. The filing
evaluation (`reports/eval/filing-eval-1.md`) added a fourth: 36 entities filed from a dictation and 82% of the owner's
vault's observations name no record they came from; every write rule passed them silently.

## Decision

1. **The definition is five tests, and the vault owns their text.** The kernel's seeded constitution gains a `## nature`
   section (Act, Task, One point, New, Bears; then the relation-not-observation rule and the five methods), delivered
   whole by `intro(kinds=["observation"])`, the only kernel kind declaring `nature`; `## global` gains one sentence: what a
   person said is an observation attributed to them, never an assessment. The engine's rules name no kind (ADR 0038,
   0043), so the tests are not in `ENGINE_RULES`. To pay for them the document bullets move under `## doc_type` and the
   inbox bullet under `## absorbed_into`; the budgets (intro L0 6,000 chars, one kind 5,120 B) are unchanged.
2. **Fields.** `nature` is how it was got: `said`, `observed`, `measured`, `estimated`, `simulated` (a hedge is content; a
   model's number is never measured). `attributed_to` is a set (a person for an org, a joint statement). `restates`
   links the same point said earlier by another speaker; corroboration is how many restate it, derived, never stored.
   `about_time` is when what it is about happens, if not on `date`. `last_seen` is when the same speaker said it last.
3. **An observation names its source.** `derived_from` is required on observation and takes the kinds a record of the
   act lives in: `call`, `source`, `doc`, `inbox`, `journal`, `experiment`. A write without one is refused with what to
   do (a field's `hint`): cite the record; for a dictation, file the dictation as an inbox item or doc first and cite it.
4. **Repetition** (owner, 2026-10-17, revising the approved T4): the same speaker stating the same point again creates
   nothing new; the agent updates the existing observation, adding the new record to its `derived_from` and setting
   `last_seen`. `date` stays the first occasion and keeps placing the file. The same point by another speaker is a new
   observation that `restates` the earlier. A speaker taking it back is `superseded_by`.
5. **Filed by month.** `{parent_path}/observations/{yyyy}/{mm}/{slug}.md`, and `Observations/{yyyy}/{mm}/{slug}.md` for
   one with no project or research (owner, Q2). The placement derives `{yyyy}/{mm}` from the kind's first `time` field
   when the id carries no date (amends ADR 0036): the calendar month of the value as written. The folder is fixed at
   create; an update of `date` does not move the file (links are `type/id`, ADR 0050).
6. **The novelty net; the server never merges.** A kind declaring `novelty: {speaker, seen}` gets candidates on create:
   after the write lands, up to five entities of the kind sharing a speaker, an `about` target or the parent (a union),
   ranked by title-word overlap (the name tier) and the search index when built (the text tier; otherwise a
   `novelty_unchecked` warning). A candidate with the same speaker and a title overlap of at least 0.6 earns
   `near_duplicate` with the update to make instead (owner, Q3: warn and land); the doctor lists the same pairs. The
   server never chooses update over create and never refuses on similarity: a refusal can lose words.
7. **`unresolved_deictic`.** A field declared `standalone` (an observation's title) holding *this, that, they, here,
   there, next week, tomorrow, yesterday* earns a write warning the doctor repeats (ADR 0052).
8. **A decision may be `tentative`**: made, not yet settled, in the `live` class. No revisit field: a revisit is a task.
9. **Vault format 4.** `a2kay migrate` moves each observation into its month folder (from `date`, else `created`;
   none is left and named), rewrites `nature` keeping the old word in `extra.nature_was`, wraps a single `attributed_to`
   in a list, and retargets an edited kind file. An observation without `derived_from` is not refused: the step names
   it, the doctor counts it (`missing: {observation.derived_from: N}`), and the next write to it asks for its source.

## Consequences

- An agent reads the definition once per kind and the server catches the repetition it missed; nothing it wrote is
  lost to a merge or a refusal.
- Excerpts on `derived_from` (a passage, a timestamp, a quote) wait for link properties; until then the words go in
  the body's `Observed` section.
- The doctor's `near_duplicate` list is the input of a later take-up job; this change only reports it.
- Amends ADR 0043 (the signal layer's job: the definition) and ADR 0036 (a folder derived from a time field).

## Rejected

- The five tests in `ENGINE_RULES`: the engine names no kind, and the owner could not edit them.
- An excerpt on the earlier observation for a repetition (approved T4, first wording): the excerpt is not built,
  and a dated excerpt on another date's file made its `date` lie; then `restates` for any repetition (this report's
  first answer): one speaker's one point became many files. The owner chose the update with `last_seen`.
- `match_only=true` on `create`: a write verb that does not write; `find` answers it.
- Refusing a create on similarity: a refusal can lose a legitimate restatement's words.
- A new `{yyyy-mm}` placeholder: `{yyyy}/{mm}` exist; only where they are read from changed.

## History

- 2026-10-17: accepted with the owner's answers to the grilling's three questions (Q1 revised the same day:
  repetition by the same speaker updates the observation, `last_seen`), plus the filing evaluation's two fixes
  (`derived_from` required on observation; decision `tentative`).

