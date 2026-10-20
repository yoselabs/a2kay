---
id: 0065
title: A judgement names its record; an excerpt names the passage; a live session is a chat conversation
statement: A decision, question, assessment or option names its record, evidence or source_lost, else is refused; entities carry excerpts {record, at, quote}; a live session is a chat conversation; format 7.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-10-20
---

# 0065 — A judgement names its record; an excerpt names the passage; a live session is a chat conversation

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
4. **A live session is a conversation.** Interlocutor is the test: a voice note to nobody stays an `inbox` item; an owner
   speaking to an agent is a `conversation` with `medium: chat`, `channel` the tool, `external_id` the harness session
   id, one per session (amends ADR 0063 item 4). `conversation` gains `external_id`; `create` with an `external_id`
   already on file returns that conversation, said so, instead of a second one. `create` takes an inline `transcript`
   text for a conversation (a text attachment, role `transcript`, no local file), and `update` takes `append_transcript`,
   a commutative add needing no version (ADR 0059). Each line carries its time of day. The agent files the session
   record and what cites it in one batch (ADR 0061 `ref_as`), and appends per filing turn, not per message.
5. **`question.answered_by`** takes a decision, experiment, observation, doc, source, conversation or person: what
   answered it, including the file or the person that did.
6. **Feedback.** The kernel constitution tells the agent to call `feedback` when a rule does not fit what it is filing,
   naming the rule and the material, instead of inventing a value to pass it; refusals of the provenance rules say so.
7. **Vault format 7** (ADR 0051), `a2kay migrate` (`a2kay_migrations/provenance.py`): stamps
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
- An inbox item as the session record: inbox means not yet evidence. One document per chat message: noise.

## History

- 2026-10-20: accepted by the owner, strict on all four kinds (a2kay-6x01.9, a2kay-wl94.12, a2kay-wl94.6).
