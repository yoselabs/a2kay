---
id: 0065
title: A judgement names its record; an excerpt names the passage; a conversation goes in finished
statement: judgements cite a record or say source_lost; entities carry excerpts {record, at, quote}; a conversation goes in finished, keyed by channel and thread, a fuller one replacing it; vault format 7.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-07
---

# 0065 — A judgement names its record; an excerpt names the passage; a conversation goes in finished

## Context

ADR 0055 and 0062 gave observation a record or a stated loss. The second filing evaluation (2026-10-20) found 28 of
64 filed entities, across every assessment, decision, question and option, with no record and no author; 0 timestamps
and 1 quote in 36 observations; and 10 of 10 dictation observations ending in `source_lost` because a live session had
nothing to cite. ADR 0063 put a dictation outside `conversation` for want of an interlocutor.

The owner chose the strictest reading (2026-10-20): a rule that only warns is a rule the model skips, and the friction a
strict rule causes is the signal for reshaping the structure. So every judgement kind is blocked, not warned, and the
agent is told to report through `feedback` whenever a rule does not fit what it is filing. Feedback is triaged for its
real cause, which may be the ontology, the API or the instructions, and is often not what the complaint names.

## Decision

1. **Judgements name their record.** `decision`, `question`, `assessment` and `option` gain `derived_from`
   (`set[link[conversation|source|doc|inbox|journal|experiment]]`: where it was decided, asked or stated) and
   `source_lost` (a string: why there is no record). `derived_from` sits beside `evidence` (the reasons); it does not
   replace it. Both `derived_from` and `source_lost` together is refused `invalid_value` on every kind (one notion of
   absence, ADR 0062).
2. **A kind may declare `any_of: [{fields, hint}]`**: at least one of the fields has content, refused `required_field`
   with the hint otherwise. `decision` and `question` declare it over `derived_from`, `source_lost`; `assessment` and
   `option` over `evidence`, `derived_from`, `source_lost` (a reasoned assessment stands on its evidence). The doctor
   applies the same rule at the same severity (ADR 0052).
3. **Excerpts.** An inline kind `excerpt` (`record: link`, `at: string`, `quote: string`) and a field
   `excerpts: list[excerpt]` on observation and the four judgements. `record` must be one of the entity's
   `derived_from` (refused); `at`, when given, must read as `H:MM:SS` or `M:SS` (a recording), `#n` (a message) or `p.n`
   (a page), refused otherwise. An excerpt is not required: a cited conversation with a transcript, or a cited source or
   doc with a written projection, and no excerpt earns the warning `excerpt_missing`; a `quote` not found in the
   projection earns `quote_not_found` (a write warning when the projection is written, otherwise the doctor). A required
   excerpt would invent locators where none exist, the failure 0062 removed.
4. **A conversation goes in finished, and a fuller one replaces it.** a2kay does not ingest conversations as they
   happen: the owner hands one over, a recording's final transcript or a few days of a chat, and an agent may file a
   live session's text when it judges it worth keeping, once, as a `medium: chat` conversation (amends ADR 0063 item 4:
   an interlocutor makes it a conversation). Nothing appends. `create` and `update` take an inline `transcript` text
   (a text attachment, role `transcript`, no local file).
   `conversation` gains `thread`: which chat, group, room or mail thread inside the `channel` it was, because the same
   people talk in different chats. It is required for `chat` and `email` and warned (`thread_missing`) for `call` and
   `meeting`. A create whose `channel` and `thread` match one on file and whose span (`started_at` to `ended_at`)
   overlaps it is refused `conflict`, naming it. A fuller version is filed as an `update` of that conversation, which
   keeps its links: its new span must contain the old one, or it is refused with both spans shown.
   A later chunk of a thread is such a fuller version, and there is still no append (amended 2026-11-18, a2kay-s9ix.3):
   the agent reads the held transcript and sends old text, a line `[gap: nothing held between <end> and <start>]`, then
   the new text, with `started_at` kept and `ended_at` moved to the new end. The span is the first to the last message
   held; it never claims the gap was heard. A `create` of a `chat` or `email` on the same `channel`, sharing a
   participant with one that ended up to 14 days before it began, earns a `later_chunk` warning naming it (at most 3,
   most recent first) with that recipe; it is advice, never a refusal. After 14 days it is a new conversation.
   Integration with the owner's transcription app (finished recordings in its own folder) is a later importer design.
5. **`question.answered_by`** takes a decision, experiment, observation, doc, source, conversation or person: what
   answered it, including the file or the person that did.
6. **Feedback.** The kernel constitution tells the agent to call `feedback` when a rule does not fit what it is filing,
   naming the rule and the material, instead of inventing a value to pass it; refusals of the provenance rules say so.
7. **Vault format 7** (ADR 0051), `a2kay migrate` (`a2kay_migrations/knowledge/provenance.py`): stamps
   `source_lost: "predates provenance fields (format 7)"` on each decision, question, assessment and option the rule
   would refuse, so no old entity is refused on its next write; touches no observation. The doctor counts this reason
   apart from other `source_lost` reasons, as the work-down list.

## Consequences

- An agent filing from a call or a live session can cite the passage, and the doctor can check the quote.
- Every judgement written from now on says where it came from or that it cannot; old ones are honest about predating it.
- Strictness will produce refusals agents dislike. Those arrive as feedback and are read for the cause, not obeyed.

## Rejected

- Graded enforcement (block decision and question, warn assessment, advise option): advice was followed 0 times in 28.
- Evidence-only provenance: ends nowhere for questions and session decisions.
- `exactly_one` on judgements: a decision's record and its evidence are different facts; both is normal.
- `at` / `quote` as scalar fields: ambiguous once a repetition adds a second record.
- Link properties on `derived_from`: engine work not yet earned; `excerpts` has the same entry shape to migrate to.
- Appending a live session per message or per filing turn: a2kay holds finished records, not streams.
- Merging two versions of a conversation: the fuller one replaces, after a same-thread, covering-span check.

## History

- 2026-11-18: item 4 amended by the owner's request (a2kay-s9ix.3): a chunk of a chat the owner pastes later joins the conversation it belongs to, as a fuller version with a `[gap: …]` line, found through the `later_chunk` warning. The window is 14 days, from a measured nothing: it is a first guess, and a frequent contact's separate chats within it will earn a false candidate (advice only).

- 2026-10-20: accepted by the owner, strict on all four kinds (a2kay-6x01.9, a2kay-wl94.12, a2kay-wl94.6).
- 2026-10-20: excerpts built (a2kay-6x01.9.2). `excerpt.record` is typed `link[any]`, the rule that it is one of `derived_from` carrying the kinds; `intro(kinds=[…])` no longer lists a link field's `targets` (its `type` spells them), which kept observation under its 5,120 B budget.
- 2026-11-07: amended by the owner (a2kay-ba8o.23, .30, .31; proper fix over minimal, reversible, no data loss).
  Item 2: a `question` also stands on `blocks` or `positions` (a question with none of the four is still refused);
  `derived_from` and `source_lost` stay exclusive. The rule is declared once as `anchors: [...]` on each claim kind
  (observation, decision, question, assessment, option) and expanded by the kind model into the `any_of` and
  `at_most_one` checks, with one hint; behaviour for every other combination is unchanged and pinned by a matrix test.
  Item 4: a statement made to an agent in a live chat is cited through the session, filed once as a `medium: chat`
  conversation (the owner's turns verbatim) whose record carries `produced_by: agent:<name>`; a harness-log job may
  replace it by update. Nothing prevents an agent writing a statement the owner did not make. A tool run is a
  `source` with `trust: low` and no author (the query in `title`, the tool in `origin`); agents and jobs are strings,
  never entities. No new field and no migration. ADR 0062 stands as written (observation is still exactly one of the two).
- 2026-11-11: an excerpt's `record` may also be one of the entity's `evidence` or `counter_evidence`, quotable but never owed an excerpt ([[0081-a-claim-is-an-assessment-under-a-research-a-quote-carries-its-language]] item 5).
