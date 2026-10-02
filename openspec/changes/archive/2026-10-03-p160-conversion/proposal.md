## Why

P160 (AI Factory) is the largest K project: 1,340 markdown files in its own typed graph — signals, hypotheses, mechanisms, questions, decisions, probes, clusters, a tension register — with its own schema and audit. ADR 0043 built ontology v2 from it, so its kinds map almost one-to-one, but the general prep would file every one of them as an artifact. Alex, 2026-10-03: "now P160".

## What Changes

- `a2kay-migrate prep-typed --folder Projects/160-ai-factory` writes manifest entries from a corpus whose files declare their own `kind:` and `id:`: one entry per typed file, with its kind, fields and links mapped to v2; the tension register split into one `question` (kind `tension`) per `## Tn` section; documents (clusters, wave reports, receipts, top-level notes) as artifacts; derived `_index.md`, tools and wire dumps left in K.
- Links: a frontmatter link list becomes relations to the target file's entry, rerouted where v2 types the field differently; an inverse field (`supersedes`, `addresses` on a hypothesis, `settles` on a decision) is written on the target. Body links `[[S001]]`, `[[T3]]` defer to the writer. A legacy id that names no file is reported and kept as text.
- Every source field is kept under `extra.k_frontmatter`; `sources:` lists are also written into the body.

## Capabilities

### Modified Capabilities
- `migration-delta`: prep for a self-typed corpus.

## Impact

`src/a2kay/cli/migration_typed.py` (new), `cli/migrate.py`, `cli/delta.py`; `cli/migration_prep.py` helpers shared. No engine or kind change.
