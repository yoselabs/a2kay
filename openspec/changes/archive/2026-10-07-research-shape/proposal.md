## Why

The research-ontology study (a2kay-k7xv, `docs/research/research-ontology.md`) and the owner's
2026-10-07 grilling settled what a research is: a question and the reasoning that answers it.
Findings that could be wrong are claims under it, backed by signals and sources; the body
summarizes. Projects take the same parts. No new kind and no new field beyond `horizon` is needed.
What blocks agents today:

- `find(parent=…, type="claim")` already returns every claim of a research in one call, but the
  row carries no status, so "what do we know and how sure" needs a read per claim.
- The bundled research kinds still declare `verdict` and `tags`, which the owner's vault dropped.
- `research.status` is free text (15 spellings in the owner's vault), so `@open` does not work, and
  a broad, never-ending research ("AI factories") has no way to say so.

## What Changes

- Bundled `research` (kernel, k): `horizon: bounded | ongoing`; `status` open/concluded/dropped
  with classes; no `verdict`, no `tags`; guidance: the body opens with `## Findings`, then
  `## Question`.
- Bundled `claim`, `question`, `option`, `probe`: `summary: [status]`; claim guidance on title scope
  and one `source` per paper.
- The owner's vault ontology gets the same `summary`, the claim and research guidance and the
  optional `horizon` field now. The `status` enum and the remap of 177 statuses wait for the
  a2kay-4865 pass, which rewrites every research body anyway (one `updated` bump, not two).

## Capabilities

### Modified Capabilities

- `bootstrap-ontology`: research shape, reasoning-part summaries.
- `validation-service`: the `known_key_in_extra` example no longer uses `verdict`.

## Impact

- Ontology YAML only: `bootstrap/packs/{kernel,k}/ontology/research.yml`,
  `bootstrap/packs/kernel/ontology/{claim,question,option,probe}.yml`; the owner's
  `.a2kay/ontology` through `ontology.update` with the daemon stopped.
- Tests: `tests/test_content_homes.py`, `tests/routers/test_doctor_content.py`.
- No entity in the owner's vault is written.
