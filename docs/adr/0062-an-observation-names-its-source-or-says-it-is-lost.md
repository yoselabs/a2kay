---
id: 0062
title: An observation names its source, or says honestly that the source is lost
statement: An observation holds exactly one of derived_from (cite the record) and source_lost (a short reason); neither or both is refused; the doctor lists source_lost ones as info.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-10-18
---

# 0062 — An observation names its source, or says honestly that the source is lost

## Context

ADR 0055 made `derived_from` required on `observation`. Older notes (a K-era research fact whose paper was never
recorded) have no record to cite, and the only way to satisfy the rule was to invent one or to leave the note
unwritable. A rule that forces a made-up citation is worse than a missing one.

## Decision

1. `observation` gains an optional `source_lost`: a short plain-text reason ("K-era research fact; the paper was
   never recorded"). `derived_from` is no longer `required`.
2. A kind may declare `exactly_one: [{fields: [a, b], hint}]`: exactly one of the fields has content. `observation`
   declares it for `derived_from` and `source_lost`. Neither is refused `required_field` naming both options, with the
   hint; both is refused `invalid_value` ("if you have a source, cite it"). A write and the doctor apply the same rule.
3. The doctor lists each entity holding `source_lost` as a finding of check `source_lost` and severity `info`, with the
   reason; the summary counts them. `info` does not fail `a2kay doctor`'s exit code. It is the count the owner works
   down as sources turn up.
4. No vault format change: a new optional field leaves old vaults readable. An observation with neither field is
   counted by the doctor as before (`missing: {observation.derived_from: N}`).

## Consequences

- Imported older notes satisfy the rule honestly, and the lost sources stay visible.
- The kernel constitution and `CONTEXT.md` state the rule (Article 13).

## Rejected

- Keeping `derived_from` required with a placeholder citation: a false record.
- Allowing both: a source in hand is cited, and the lost-reason would then contradict it.
- A `warn` finding for `source_lost`: the owner chose it as information, not a defect to fail the doctor.

## History

- 2026-10-18: accepted by the owner (amends ADR 0055 item 3, which made derived_from required alone).
