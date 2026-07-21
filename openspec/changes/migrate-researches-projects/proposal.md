## Why

`source-and-decision-kinds` shipped the ontology (`source` citation kind + the
`adr` → `decision` rename) *precisely so that* K's `Researches/` and `Projects/`
folders can be migrated losslessly — those folders hold atomic findings, actual
choices made, long-form reasoning, and per-research bibliographies of 40+ citations
that neither a bare narrative doc nor the `statements`-only pattern could represent.
That migration is the deferred follow-up 4.2 of `source-and-decision-kinds`: a
separate, later, high-volume change that *consumes* the now-shipped ontology. Filing
it here so the intent is not lost.

## What Changes

- Migrate `Researches/` and `Projects/` content in the K vault onto the shipped
  ontology: findings/reasoning as the appropriate kinds, choices as `decision`
  entities, and each bibliography citation as a top-level `source` entity
  (`Sources/{id}-{slug}/README.md`) reused/evidence-linked across many owners rather
  than duplicated per research.
- High-volume, human-reviewed content migration — scope, batching, and a
  read-first/verify strategy to be shaped when this change is picked up.

## Impact

- K vault content under `Researches/` and `Projects/` (and the shared `Sources/`
  tree) — human-gated, high-volume.
- Depends on `source-and-decision-kinds` (shipped/archived) and, ideally, the
  `source-vs-artifact-authoring-rule` guidance landing first.
- Likely no `src/` changes (data migration), so may archive with `--skip-specs`.
- Tasks are intentionally not broken down yet — this is a stub to be shaped later.
