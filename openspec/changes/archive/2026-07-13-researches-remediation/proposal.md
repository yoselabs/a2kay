# Researches Remediation

## Why

Two independent audits (2026-07-10) of the completed K→a2kay-vault `Researches/`
migration found systematic, rule-detectable gaps: structured sub-corpus content
(411 axes/analysis files), bulk source corpora (175 files), 15 final binary
deliverables, inline decision registers never promoted, and statements shipped
with `evidence: []` despite rich sourcing in K. Fidelity is otherwise healthy
(2×A, 7×B, 1×C on the 10 largest folders) — the losses are concentrated,
enumerable, and fully recoverable while K still exists. K deprecation is blocked
until this lands.

## What Changes

- Backfill `scoping_doc` children (~130 files across 22 research folders,
  excluding the deferred R008/R129 bulk corpora) per runbook §3b.
- Create `source` children for R153's 3 sources; R129's 172 stay deferred.
- Promote inline numbered decision registers to `decision` children (R031
  D1–D21 live subset, R043's remaining majors, R026's 3 missing).
- Backfill empty `evidence` arrays vault-wide where K holds the citations
  (confirmed: R074, R031, R043 + sweep for the rest).
- Prove the binary attachment pipeline on one file, then attach the 15 final
  binaries (incl. R004's 5 contract PDFs) as `artifact` entities with
  `role: source` attachments.
- Re-route R028's `projects/` subdirs to their owning `Projects/` entities
  (runbook I10 ownership invariant).
- Independent model-pinned QA pass (Sonnet auditors, mechanical counts +
  fidelity grades) gating completion.
- Orchestration constraint: all content passes run on `general-purpose`
  subagents with explicit `model:` pins (sonnet/opus) — never forks — so no
  bulk content is processed by the orchestrator's model.

Out of scope (deferred, tracked in vault backlog + runbook §7): R008's 139
eval transcripts, R129's 172-source + 48-file corpus, hypothesis registers
(blocked on the `register` kind decision), hollow timelines (no K-side source
for Researches; engine/template issue), Projects-side remediation (separate
change).

## Capabilities

### New Capabilities

- `vault-remediation-process`: the repeatable remediation contract — gap
  classes, per-class mapping rules (runbook §3b/§4/I10), batch orchestration
  with model pins, and the QA gate that defines "complete".

### Modified Capabilities

<!-- none — this is vault-content work; no engine spec-level behavior changes.
     The one engine mechanism exercised (attachment projection) is used as
     specced, not modified. -->

## Impact

- `a2kay-vault` repo: ~150 new entities (scoping_docs, sources, decisions,
  artifacts), evidence-field updates across existing research entities, one
  `sync` at completion.
- `a2kay-vault/migration-runbook.md` + `backlog.md`: status updates.
- No `a2kay` engine code changes. First real exercise of the
  attachment-projection job against real binaries; failures feed
  `docs/backlog.md`, not this change.
- K (`~/Documents/Knowledge/Researches/`): read-only source; nothing deleted.
