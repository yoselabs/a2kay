---
id: 0092
title: A claim challenges across kinds and never retires an owner's decision
statement: An assessment may challenge a decision or observation and rest on a decision; only a decision supersedes an observation; no claim retires a decision or doc, and a decision is never evidence.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-20
---

# 0092 — A claim challenges across kinds and never retires an owner's decision

1. **`contradicts` takes an assessment, a decision or an observation**, stored on the newer claim; the challenged entity
   is untouched. Its contested-by list is `find(backlinks_of=…, edge=contradicts)`, not a stored field. `gap_conflict`
   reads it when both sides are live.
2. **`depends_on` takes a decision**: a premise taken as given.
3. **A decision is never `evidence`.** `decision.evidence` points at assessments, so the reverse is circular, and a
   decision with no record under it would satisfy the "supported needs evidence" check.
4. **An observation may be superseded by a decision** (a2kay-jvwe). An assessment supersedes only an assessment; a
   decision or doc is not retired by a claim: `decided_by` is a person, and an importing agent must not overrule them.
5. **An assessment carries `date`**, when it was last weighed against the evidence, with `time: date` so `find` filters
   and orders on it through `when`. Not derived from the evidence's dates; `expires` stays the end of validity; no
   `review_by`, no `practice` kind.
6. **`gap_cites_done`** (info): a statement whose `evidence` or `depends_on` names a retired or refuted assessment.

### Consequences

Additive: optional field, wider link unions; existing vaults load unchanged. Narrowing a union later is the breaking
direction, so each was widened by the least that serves a named case. An assessment's old "as of Nov 2026" titles are a
one-off vault cleanup, not an engine change.

## History

- 2026-11-20: accepted. Feedback from an agent import (2026-11-19, rounds 1-2) found newer evidence touching decisions, observations and docs that `superseded_by` and `contradicts` could not reach; Fable reviewed the proposals before any was built. Refused: `contested_by` (computed by backlinks), `review_by` (`expires` covers it), a `practice` kind, a section fallback for `read`, a `relationship.status: external`.
- 2026-11-20: round 3 of the same feedback. Added `source.interest` (`seller`, `vendor`; absent means none) so the rule that a claim resting only on its own vendor's sources is not `supported` has a field to read (a2kay-h9gp); no doctor check until it holds data. Excerpt `at` also takes a commit (`@sha`, `@sha:L10-12`, a2kay-yzj5). Refused: free-text `source.author`.
