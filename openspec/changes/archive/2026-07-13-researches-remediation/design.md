# Design — Researches Remediation

## Context

The bulk Researches/ migration (2026-07-09) is slug-complete (140/140) but two
audits found five gap classes. All rules needed to fix them now exist in
`a2kay-vault/migration-runbook.md` (§1 invariants, §2 statement contract, §3b
Researches mapping, §3c derived-views, §3d/I10 ownership, §4 binary rules).
Constraints: vault is single-writer (sequential batches only); orchestrator runs
on Fable and must not process bulk content itself (cost); K is read-only source.

## Goals / Non-Goals

**Goals:** close the five unblocked gap classes; prove the binary attachment
pipeline; leave a QA-graded, evidence-populated Researches tree; keep cost low
via model-pinned subagents.

**Non-Goals:** R008/R129 bulk corpora (deferred); hypothesis registers (blocked
on `register` kind); hollow-timeline backfill (no K source for Researches —
engine/template concern); Projects-side remediation; any engine code change.

## Decisions

- **D1. Model pinning: `general-purpose` agents with explicit `model:`, never
  forks.** Forks inherit the orchestrator's model (Fable) and ignore overrides.
  Mechanical passes (scoping_doc/source creation, evidence backfill) → sonnet;
  none of the batches need opus-level judgment since rules are mechanical.
  Alternative (forks, as used in the original migration) rejected on cost.
  Trade-off accepted: general-purpose agents lack conversation context, so each
  batch prompt must carry the contract — mitigated by pointing them at the
  runbook file, which is now the durable contract.
- **D2. Binary pipeline proven before batch.** One attachment
  (R004 contract PDF) end-to-end: `entity_create` artifact + `file` +
  `attachment_role: source` → wait for `project-attachment` job →
  verify `projection_status: done` and projected body. Only then the other 14.
  Alternative (batch blind) rejected: mechanism has never run against real
  binaries; docling failures would corrupt 15 entities instead of 1.
- **D3. Evidence backfill is an update pass, not re-migration.** Sweep =
  `graph_query`/read all research entities; for statements with `evidence: []`,
  re-read the K folder's sources and attach citations. Never rewrite statement
  content (claims are immutable; only corroboration is added).
- **D4. R028 ownership re-route: link, don't move.** Its `projects/{Umbrella Steel,…}`
  subdirs duplicate content owned by vault `Projects/` entities. Add
  cross-links from research/187 to the owning projects; migrate any content
  found ONLY in R028 to the owner. Nothing duplicated into two entities.
- **D5. QA gate defines done.** Two independent sonnet auditors after
  remediation: (a) mechanical re-census (same counts as the gap audit — all
  gaps must read 0 or explicitly-deferred), (b) fidelity re-grade of the same
  10 folders (target: no C grades except known-deferred R037, no new losses).
  Completion is the auditors' report, not the workers' self-report (runbook I9
  generalized).

## Risks / Trade-offs

- [Attachment projection fails on real PDFs/xlsx] → D2 proves on 1 file;
  failures land in `a2kay/docs/backlog.md`; binaries wait, rest of change
  proceeds.
- [DuckDB churn under ~150-entity write load re-triggers WAL corruption] →
  content-hash short-circuit shipped 2026-07-09 removes the known cause;
  batches stay sequential; if it recurs, stop and treat as engine bug.
- [Sonnet agents mis-apply §2 evidence-vs-attributed_to] → runbook carries the
  explicit contract; QA fidelity pass checks a sample of new entities.
- [scoping_doc first-ever use reveals template/schema defects] → first batch is
  the smallest (single-folder), acting as the scoping_doc pilot.

## Migration Plan

Sequential: pilot (D2 binary + first scoping_doc folder) → 3–4 sonnet batches
by gap class → R028 re-route → QA gate → runbook/backlog status update → one
`sync`. Rollback: git revert on the vault repo; derived stores rebuild from
markdown.

## Open Questions

- None blocking. R008/R129 bulk treatment and the `register` kind are
  deliberately parked in runbook §7 / vault backlog.
