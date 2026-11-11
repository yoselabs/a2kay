---
id: 0081
title: A claim is an assessment under a research; a quote carries its language and its translation
statement: a claim is an assessment under a research, not a new kind or plugin; the kernel gains excerpt lang and translation, evidence-cited excerpts and source author and lang, and loses assessment confidence.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-10
---

# 0081 — A claim is an assessment under a research; a quote carries its language and its translation

## Context

A downstream user (a learning-and-development business) asked for a `claim` type: a statement specific enough to be
wrong, its topic, evidence with a quote in the original language plus an English translation, a counter-source or the
searches tried, a standing, a re-check date and a log of field outcomes. They also reported four gaps in a2kay.
Two consultants (Opus and Fable) read the kernel independently, then each defended and cut the other's design.

The owner's constraints: an ontology change reaches every vault (that is how updates and opinionated plugins ship), so a
narrow vocabulary does not belong in it; and no second type for a job a kind already does (ADR 0043).

## Decision

1. **A claim is an `assessment`; a topic is an ongoing `research`.** No `claim` kind, no `topic` kind, no plugin and no
   aspect. `status` is the standing (supported, contested, refuted); `expires` is the re-check date, a re-check being a
   Trail line and a later `expires`. The grid rows are `find(parent=<research>, type=assessment)`.
2. **A field outcome is an observation.** The engagement is a `project`, its debrief a `doc`; the outcome is an
   `observation` `derived_from` the debrief, filed under the claim's `evidence` when it worked and `counter_evidence`
   when it failed. Nothing new.
3. **A search that found nothing is a tool-run `source`** (ADR 0065, `trust: low`, query in `title`) and is cited in
   `counter_evidence`, never `evidence`: it is a failed attempt to refute, not support. "A counter-source or the searches
   tried" is a rule for a vault's constitution, not a schema rule.
4. **`excerpt` gains `lang` and `translation`.** `quote` stays in the source's language, so `quote_not_found` still checks
   the source text. `no_excerpt: translated` is retired (ADR 0072): translation is no reason a quote cannot be given.
5. **An excerpt's `record` may be one of the entity's `evidence` or `counter_evidence` as well as `derived_from`**
   (amends ADR 0065 item 3): a finding drawn from three papers is rarely stated in any of them.
6. **`source` gains `author`** (`set[link[person|org]]`; `provided_by` is who handed the document over) and `lang`.
   Strength stays the record's form; whether an author has a stake is not a field. A claim resting only on its own
   vendor's sources is not `supported`: guidance, read by the agent.
7. **`assessment.confidence` is removed.** ADR 0043 item 4 says confidence is read from status and evidence strength;
   the field contradicted it. A vault migration strips it from existing entities.
8. **`read(refs=…)` takes flat items, as ADR 0074 decided.** The tool description said `{ref, options}`; it is corrected,
   and a scenario pins both the accepted and the refused spelling.
9. **The per-kind `intro` contract budget rises from 5,120 B to 5,400 B** (amends ADR 0052): the two new excerpt fields
   take the observation write contract to 5,117 B, and the kind's constitution rules would be shed whenever the owner
   adds any of their own.

## Consequences

- The requester's registry fits the kernel with one reshaping: their `roles` and `formats` are not fields. A project's
  `tags` marks a workshop's audience; the rubric rule is guidance plus a `find` over linked docs.
- No write can refuse a rubric put on a stale or unsupported claim. Staleness cannot be a write rule at all (time passes
  without a write); the doctor's `expired` finding is its check.
- `source_type` is already a free string, so `course` works; `find(where={"expires<": date})` already works.

## Rejected

- A `claim` or `topic` kind, a `coach` plugin or a vault-local aspect: duplicates `assessment` and `research`; a niche
  vocabulary shipped to every vault.
- `counter_search` field: a search is a source, and "counter or searches" is a vault rule.
- `self_interested` on `source`: bias is relative to the claim, `find` cannot join across evidence links, and nothing
  would compute with it. Revisit when a rule or query will use it.
- A `coach.outcome` inline kind, a `field_log` list, a stored snapshot hash (the attachment is already hashed), tier
  fields, aspect conditions with set-membership matching (three engine features for one vault's rule).

## History

- 2026-11-10 — accepted.
- 2026-11-11 — the budget line added (ticket a2kay-jqro.1).
