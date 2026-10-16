---
id: 0043
title: Ontology v2 — one job per kind
statement: Ontology v2: every kind has one job, in four layers (documents, signal, claim, option/decision/question/probe) plus lists, capture and containers; enforcement is generic kind conditions.
concerns: [ontology]
status: accepted
decided_by: Alex
updated: 2026-10-02
---

# 0043 — Ontology v2 — one job per kind

## Decision

1. **Kinds and their jobs** — see the glossary's "Kinds" section; each `when_to_use` names the neighbour it must not be confused with.
2. **A hypothesis is a claim.** An open claim names what would prove it wrong; a finding is a supported claim with `expires`; a need is a claim. Reverses D2, whose own trigger fired: P160 hypotheses carry `supported_by`, `contradicted_by` and `depends_on`, which a `register_item` cannot type.
3. **`statement` is removed.** _(Amended 2026-10-16, see History: an undated fact becomes a claim only when referenced.)_ A dated, attributed fact about a holder is a `signal` `about` it; an undated judgement is a `claim` about it. The holder keeps identity fields only. The dry runs hesitated on statement vs signal vs claim 8 times in 52 files; a tie-break rule moved the hesitation, it did not remove it.
4. **Confidence is not a field.** It is read from a claim's status and the strength of its evidence, on one five-step ladder: felt < asserted < reported < documented < measured.
5. **Every cited document is a `source`**, one per URL (`unique: [url]`). `statement.citations` and the "fold a single citation, promote when reused" rule go: they were two spellings of one thing.
6. **No `area` kind.** A project has `horizon: bounded | ongoing`; an ongoing project has no done status, and a bounded one names its ongoing parent in `part_of`.
7. **Enforcement is generic.** A kind may sit at the root or under a parent (`root_pattern`), declares enforced enums, `conditions` (refuted needs counter-evidence; a probe needs `## Outcomes` before it runs) and `unique` fields. None of it names a kind in engine code.

## Context

- Design record: `docs/design/ontology-v2-draft.md`; change: `openspec/changes/ontology-v2/`.
- Vault, measured 2026-10-01: scoping_doc 215, decision 154, artifact 105, register_item 82, source 63, signal 11; 231 of 235 timelines were the same empty skeleton; 0 stages.
- K holds four home-made versions of "claim + evidence + status" (K hypothesis registers, P160 hypotheses, P126 findings, R167 `claims.yaml`) and three of "dated quote from a source".
- Dry runs: v1 of the set gave a median of 2 and a mean of 6 entities per K file; the decompose-on-reference rule brought it to 1 and 2.1.

## Rejected

- **The 12-kind minimal set** (decision, signal, hypothesis, mechanism, question, probe all as `register_item` with `item_kind`): fewer kinds, but every link becomes `link[register_item]` and `link_target` can no longer refuse a decision where a claim belongs.
- **Keeping `statement` with a tie-break rule**: see Decision 3.
- **A grace mode for converted data**: the conversion maps every stored value or stops; validation has one mode.
- **An `area` kind** (PARA): Alex judged a field enough.

## Consequences

- The existing vault is converted once (`ontology-v2-conversion`), as one reviewable commit.
- Tests that need a generic page kind install a test-only `note`; the product ships none.
- Sensitivity (`private` entities) was postponed to its own change (`a2kay-4jm`).

## History

- 2026-10-02: decided (Alex, 2026-10-01/02, after three independent designs, a red team, a prior-art review and two dry runs over 52 and 66 K files; OpenSpec change `ontology-v2`).
- 2026-10-02: reverses ontology-decisions D2 (hypothesis as `register_item`) and the statement `citations` fold rule (migration-runbook §2); removes `statement`, `scoping_doc`, `note`, `timeline`, `stage`, `purchase_list` and `dropped_file`. Amends [[0038-links-are-declared-in-the-ontology]] and [[0037-core-kinds]] on `statement` and `dropped_file`.
- 2026-10-16: item 3 amended (a2kay-6g7p.4). Original clause: "an undated judgement is a `claim` about it." Replaced: an undated fact about a holder becomes a `claim` only when something references it or it has a status of its own (the glossary's "decompose only on reference"); otherwise it stays as body text on the holder. The signal half of item 3 (a dated, attributed fact is a `signal` `about` the holder) is unchanged.
