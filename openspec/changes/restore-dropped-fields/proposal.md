## Why

The K migration dropped every frontmatter key the vault kinds did not declare (mcp-feedback r4 §3.2,
§4). The owner chose which ones come back as fields (docs/research/dropped-fields-plan.md, Decision;
bead a2kay-p0h0.77).

## What Changes

- call: `event_title`, `organiser`; attendees into the existing `participants` (plain names).
- claim: `confidence` (`low | medium | high`). The guidance no longer says confidence is not a field.
- decision: `decided_by` (`owner | session`), shown in the summary.
- probe: `settles` becomes a list of links.
- Vault: the kinds updated, and the values restored once from the K files named by `extra.k_source`
  (a script outside the repo; the migration code stays deleted). K's signal strengths `vendor-claim`,
  `anecdote`, `reasoned` go into the body as text, not a field.

## Impact

- Specs: probe-kind, claim-kind, bootstrap-ontology.
- Code: kernel pack `call.yml`, `claim.yml`, `decision.yml`, `probe.yml`.
